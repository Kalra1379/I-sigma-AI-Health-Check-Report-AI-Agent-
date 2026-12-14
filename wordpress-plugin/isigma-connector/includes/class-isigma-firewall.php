<?php
/**
 * Application firewall and login protection (Wordfence-style), each switched on through a
 * reversible iSigma setting.
 *
 *   firewall     blocks requests carrying SQL injection, XSS, path traversal, code injection, PHP
 *                uploads or known attack-tool signatures. It inspects the URL path, query string,
 *                form fields, JSON / raw request bodies (REST API) and cookies, after decoding them
 *                up to three times (double-encoding tricks). Logged-in editors and admins are never blocked.
 *                It runs as early as WordPress allows: from a small must-use loader when that can be
 *                written (before every normal plugin), otherwise when this plugin loads, and at the
 *                latest on plugins_loaded.
 *   limit_login  locks an IP for 30 minutes after 5 failed logins in 15 minutes (wp-login, XML-RPC and
 *                application passwords), blocks XML-RPC "multicall" password guessing and shows the
 *                same error for a wrong username and a wrong password.
 *
 * Visitor IP: REMOTE_ADDR by default. Proxy headers (Cloudflare, X-Real-IP, X-Forwarded-For) are only
 * trusted when the site owner picks that proxy in Settings → iSigma Connector; otherwise anyone could
 * fake an address to dodge login lockouts.
 *
 * Also records security events (new administrators) for the iSigma security center.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Firewall {

	const MAX_FAILS  = 5;
	const WINDOW     = 900;
	const LOCK       = 1800;
	const MAX_BODY   = 65536;
	const MU_FILE    = '0-isigma-firewall.php';
	const PROXIES    = array( 'none', 'cloudflare', 'x_real_ip', 'x_forwarded_for' );

	private static $inspected = false;

	public static function rules() {
		return array(
			'sql_injection'  => '/(union(\s|\/\*.*?\*\/|\+)+(all(\s|\+)+)?select\b|select.{1,80}from.{1,80}information_schema|\bsleep\s*\(\s*\d+\s*\)|benchmark\s*\(\s*\d+|\b(or|and)\s+[\'"]?\d+[\'"]?\s*=\s*[\'"]?\d+[\'"]?\s*(--|#|\/\*)|\bwaitfor\s+delay\s+\'|\bextractvalue\s*\(|\bupdatexml\s*\()/i',
			'xss'            => '/(<script\b|javascript\s*:|<[a-z]+[^>]*\bon(error|load|mouseover|focus|toggle|animationstart)\s*=|<svg[^>]*\bon\w+\s*=|<iframe\b|<object\b|<embed\b)/i',
			'path_traversal' => '/(\.\.\/|\.\.\\\\|\/etc\/passwd|\/proc\/self\/environ|php:\/\/(input|filter)|data:\/\/text|expect:\/\/|phar:\/\/|zip:\/\/|\/wp-config\.php)/i',
			'code_injection' => '/(\bbase64_decode\s*\(|\beval\s*\(|\bsystem\s*\(|\bshell_exec\s*\(|\bpassthru\s*\(|\bproc_open\s*\(|`\s*(wget|curl)\s|\$\{jndi:)/i',
			'attack_tool'    => '/(sqlmap|nikto|masscan|zgrab|acunetix|nessus|dirbuster|wpscan|nuclei|havij|fimap|commix|xsstrike)/i',
		);
	}

	// ---------------------------------------------------------------- start-up
	/**
	 * Earliest check: called from the must-use loader (before normal plugins) and when this plugin
	 * file loads. WordPress cannot tell yet who is logged in, so requests carrying a login cookie are
	 * checked a moment later in init(), where the cookie is validated (a fake cookie is still checked).
	 */
	public static function early() {
		if ( self::$inspected || ! class_exists( 'ISigma_Hardening' ) || ! ISigma_Hardening::on( 'firewall' ) ) {
			return;
		}
		if ( self::has_login_cookie() ) {
			return;
		}
		self::$inspected = true;
		self::inspect_request();
	}

	public static function init() {
		if ( ISigma_Hardening::on( 'firewall' ) && ! self::$inspected ) {
			self::$inspected = true;
			if ( ! ( is_user_logged_in() && current_user_can( 'edit_posts' ) ) ) {
				self::inspect_request();
			}
		}
		if ( ISigma_Hardening::on( 'limit_login' ) ) {
			add_filter( 'authenticate', array( __CLASS__, 'gate' ), 30, 1 );
			add_action( 'wp_login_failed', array( __CLASS__, 'failed' ) );
			add_action( 'application_password_failed_authentication', array( __CLASS__, 'failed' ) );
			add_action( 'wp_login', array( __CLASS__, 'success' ) );
			add_filter( 'xmlrpc_methods', array( __CLASS__, 'no_multicall' ) );
			add_filter( 'login_errors', array( __CLASS__, 'generic_login_error' ) );
		}
		add_action( 'set_user_role', array( __CLASS__, 'role_changed' ), 10, 3 );
		add_action( 'user_register', array( __CLASS__, 'registered' ) );
	}

	private static function has_login_cookie() {
		foreach ( array_keys( $_COOKIE ) as $k ) {
			if ( 0 === strpos( (string) $k, 'wordpress_logged_in_' ) ) {
				return true;
			}
		}
		return false;
	}

	// ---------------------------------------------------------------- visitor IP
	public static function proxy_mode() {
		$m = (string) get_option( 'isigma_trusted_proxy', 'none' );
		return in_array( $m, self::PROXIES, true ) ? $m : 'none';
	}

	/** The visitor's IP. Proxy headers are used only when the owner said which proxy sits in front. */
	public static function ip() {
		$remote = isset( $_SERVER['REMOTE_ADDR'] ) ? trim( (string) $_SERVER['REMOTE_ADDR'] ) : '';
		$remote = filter_var( $remote, FILTER_VALIDATE_IP ) ? $remote : '0.0.0.0';
		$mode   = self::proxy_mode();
		$cand   = null;
		if ( 'cloudflare' === $mode && ! empty( $_SERVER['HTTP_CF_CONNECTING_IP'] ) ) {
			$cand = trim( (string) $_SERVER['HTTP_CF_CONNECTING_IP'] );
		} elseif ( 'x_real_ip' === $mode && ! empty( $_SERVER['HTTP_X_REAL_IP'] ) ) {
			$cand = trim( (string) $_SERVER['HTTP_X_REAL_IP'] );
		} elseif ( 'x_forwarded_for' === $mode && ! empty( $_SERVER['HTTP_X_FORWARDED_FOR'] ) ) {
			// the right-most address was added by the trusted proxy itself; anything left of it can be forged
			$list = array_map( 'trim', explode( ',', (string) $_SERVER['HTTP_X_FORWARDED_FOR'] ) );
			$cand = end( $list );
		}
		return ( $cand && filter_var( $cand, FILTER_VALIDATE_IP ) ) ? $cand : $remote;
	}

	/** Shown in the settings page: a proxy header is present but not trusted yet. */
	public static function proxy_hint() {
		foreach ( array( 'HTTP_CF_CONNECTING_IP' => 'cloudflare', 'HTTP_X_REAL_IP' => 'x_real_ip', 'HTTP_X_FORWARDED_FOR' => 'x_forwarded_for' ) as $h => $m ) {
			if ( ! empty( $_SERVER[ $h ] ) ) {
				return $m;
			}
		}
		return null;
	}

	// ---------------------------------------------------------------- request inspection
	/** Decode up to three times, so %252e%252e%252f (double encoded) is seen as ../ */
	public static function decode( $s ) {
		$s = (string) $s;
		for ( $i = 0; $i < 3; $i++ ) {
			$d = rawurldecode( str_replace( '+', ' ', $s ) );
			$d = html_entity_decode( $d, ENT_QUOTES | ENT_HTML5, 'UTF-8' );
			if ( $d === $s ) {
				break;
			}
			$s = $d;
		}
		return str_replace( "\0", '', $s );
	}

	/** Is this a signed call from the iSigma platform to the Connector's own REST routes? */
	private static function is_isigma_call() {
		$uri    = isset( $_SERVER['REQUEST_URI'] ) ? (string) $_SERVER['REQUEST_URI'] : '';
		$path   = (string) wp_parse_url( $uri, PHP_URL_PATH );
		$home   = rtrim( (string) wp_parse_url( home_url( '/' ), PHP_URL_PATH ), '/' );
		$prefix = function_exists( 'rest_get_url_prefix' ) ? rest_get_url_prefix() : 'wp-json';
		$route  = null;
		if ( preg_match( '#^' . preg_quote( $home . '/' . $prefix, '#' ) . '/isigma/v1/([a-z-]+)/?$#', $path, $m ) ) {
			$route = $m[1];
		} elseif ( isset( $_GET['rest_route'] ) && preg_match( '#^/isigma/v1/([a-z-]+)/?$#', (string) $_GET['rest_route'], $m )
			&& in_array( $path, array( $home . '/', $home . '/index.php', $home ), true ) ) {
			$route = $m[1];
		}
		if ( ! $route ) {
			return false;
		}
		// the URL alone proves nothing: the request must also carry a valid iSigma signature
		$h = function ( $n ) {
			$k = 'HTTP_' . strtoupper( str_replace( '-', '_', $n ) );
			return isset( $_SERVER[ $k ] ) ? (string) $_SERVER[ $k ] : '';
		};
		$q = $_GET;
		unset( $q['rest_route'] );
		return class_exists( 'ISigma_Auth' ) && true === ISigma_Auth::check_signature(
			isset( $_SERVER['REQUEST_METHOD'] ) ? (string) $_SERVER['REQUEST_METHOD'] : 'GET',
			$route, $q, (string) file_get_contents( 'php://input' ),
			$h( 'x-isigma-timestamp' ), $h( 'x-isigma-nonce' ), $h( 'x-isigma-signature-v2' )
		);
	}

	public static function inspect_request() {
		if ( ( defined( 'WP_CLI' ) && WP_CLI ) || ( defined( 'DOING_CRON' ) && DOING_CRON ) ) {
			return;
		}
		$uri = isset( $_SERVER['REQUEST_URI'] ) ? (string) $_SERVER['REQUEST_URI'] : '';
		$ua  = isset( $_SERVER['HTTP_USER_AGENT'] ) ? (string) $_SERVER['HTTP_USER_AGENT'] : '';
		if ( preg_match( self::rules()['attack_tool'], $ua ) ) {
			self::block( 'attack_tool', $uri );
		}
		$parts = array( 'path' => self::decode( (string) wp_parse_url( $uri, PHP_URL_PATH ) ) );
		if ( $_GET ) {
			$parts['query'] = self::decode( self::flatten( $_GET ) );
		}
		if ( $_POST ) {
			$parts['post'] = self::decode( substr( self::flatten( $_POST ), 0, self::MAX_BODY ) );
		}
		if ( $_COOKIE ) {
			$parts['cookie'] = self::decode( substr( self::flatten( $_COOKIE ), 0, self::MAX_BODY ) );
		}
		$type = isset( $_SERVER['CONTENT_TYPE'] ) ? strtolower( (string) $_SERVER['CONTENT_TYPE'] ) : '';
		if ( ! $_POST && false === strpos( $type, 'multipart/' ) ) {
			// REST API / JSON / XML bodies never reach $_POST
			$raw = (string) @file_get_contents( 'php://input', false, null, 0, self::MAX_BODY );
			if ( '' !== $raw ) {
				if ( self::is_isigma_call() ) {
					return; // signed iSigma call: authenticated and inspected by the Connector itself
				}
				$json           = json_decode( $raw, true );
				$parts['body']  = self::decode( is_array( $json ) ? self::flatten( $json ) : $raw );
			}
		}
		if ( ! empty( $_FILES ) ) {
			foreach ( $_FILES as $f ) {
				foreach ( (array) ( $f['name'] ?? array() ) as $n ) {
					if ( is_string( $n ) && preg_match( '/\.(php\d?|phtml|phar|pht|shtml)(\.|$)/i', $n ) ) {
						self::block( 'php_upload', $uri );
					}
				}
			}
		}
		$hay = implode( "\n", $parts );
		foreach ( self::rules() as $rule => $rx ) {
			if ( 'attack_tool' !== $rule && preg_match( $rx, $hay ) ) {
				self::block( $rule, $uri );
			}
		}
	}

	/** keys and values of nested arrays as text */
	private static function flatten( $a, $depth = 0 ) {
		if ( ! is_array( $a ) ) {
			return (string) $a;
		}
		if ( $depth > 6 ) {
			return '';
		}
		$out = array();
		foreach ( $a as $k => $v ) {
			$out[] = $k . '=' . ( is_array( $v ) ? self::flatten( $v, $depth + 1 ) : ( is_scalar( $v ) ? (string) $v : '' ) );
		}
		return implode( '&', $out );
	}

	private static function block( $rule, $uri ) {
		self::log( 'blocked', $rule, $uri );
		if ( ! headers_sent() ) {
			status_header( 403 );
			nocache_headers();
			header( 'Content-Type: text/plain; charset=utf-8' );
		}
		exit( 'Blocked by the site firewall. If this was a mistake, contact the site owner.' );
	}

	// ---------------------------------------------------------------- must-use loader (runs before normal plugins)
	public static function mu_path() {
		return ( defined( 'WPMU_PLUGIN_DIR' ) ? WPMU_PLUGIN_DIR : WP_CONTENT_DIR . '/mu-plugins' ) . '/' . self::MU_FILE;
	}

	/** Write (firewall on) or remove (firewall off) the early loader. Returns true or a WP_Error. */
	public static function sync_mu_loader() {
		$file = self::mu_path();
		$on   = ISigma_Hardening::on( 'firewall' );
		if ( ! $on ) {
			if ( file_exists( $file ) && false !== strpos( (string) @file_get_contents( $file ), 'iSigma firewall early loader' ) ) {
				@unlink( $file );
			}
			return true;
		}
		$dir = dirname( $file );
		if ( ! is_dir( $dir ) && ! wp_mkdir_p( $dir ) ) {
			return new WP_Error( 'isigma_mu', 'mu-plugins folder is not writable' );
		}
		$inc    = ISIGMA_DIR . 'includes/';
		$plugin = plugin_basename( ISIGMA_FILE );
		$code   = "<?php\n/**\n * Plugin Name: iSigma firewall early loader\n * Description: Runs the iSigma Connector firewall before other plugins. Created and removed automatically by the iSigma Connector.\n */\n"
			. "if ( ! defined( 'ABSPATH' ) ) { exit; }\n"
			. '$isigma_inc = ' . var_export( $inc, true ) . ";\n"
			. 'if ( ( in_array( ' . var_export( $plugin, true ) . ", (array) get_option( 'active_plugins', array() ), true )\n"
			. "\t\t|| ( is_multisite() && array_key_exists( " . var_export( $plugin, true ) . ", (array) get_site_option( 'active_sitewide_plugins', array() ) ) ) )\n"
			. "\t&& file_exists( \$isigma_inc . 'class-isigma-firewall.php' ) && file_exists( \$isigma_inc . 'class-isigma-hardening.php' ) ) {\n"
			. "\trequire_once \$isigma_inc . 'class-isigma-hardening.php';\n"
			. "\trequire_once \$isigma_inc . 'class-isigma-auth.php';\n"
			. "\trequire_once \$isigma_inc . 'class-isigma-firewall.php';\n"
			. "\tISigma_Firewall::early();\n}\n";
		return false !== @file_put_contents( $file, $code ) ? true : new WP_Error( 'isigma_mu', 'Could not write the early loader' );
	}

	// ---------------------------------------------------------------- login protection
	private static function key() {
		return 'isigma_ll_' . md5( self::ip() );
	}

	public static function gate( $user ) {
		$d = get_transient( self::key() );
		if ( is_array( $d ) && ! empty( $d['locked_until'] ) && $d['locked_until'] > time() ) {
			return new WP_Error( 'isigma_locked', sprintf( 'Too many failed login attempts. Try again in %d minutes.', ceil( ( $d['locked_until'] - time() ) / 60 ) ) );
		}
		return $user;
	}

	public static function failed() {
		$d = get_transient( self::key() );
		$d = is_array( $d ) ? $d : array( 'fails' => array(), 'locked_until' => 0 );
		$d['fails']   = array_values( array_filter( $d['fails'], function ( $t ) {
			return $t > time() - ISigma_Firewall::WINDOW;
		} ) );
		$d['fails'][] = time();
		if ( count( $d['fails'] ) >= self::MAX_FAILS ) {
			$d['locked_until'] = time() + self::LOCK;
			$d['fails']        = array();
			self::log( 'lockout', 'login', isset( $_SERVER['REQUEST_URI'] ) ? (string) $_SERVER['REQUEST_URI'] : 'wp-login.php' );
		}
		set_transient( self::key(), $d, self::LOCK + self::WINDOW );
	}

	public static function success() {
		delete_transient( self::key() );
	}

	/** system.multicall lets one request try hundreds of passwords; nothing normal needs it. */
	public static function no_multicall( $methods ) {
		unset( $methods['system.multicall'] );
		return $methods;
	}

	/** Same message for an unknown username and a wrong password, so usernames cannot be discovered. */
	public static function generic_login_error( $msg ) {
		if ( false !== stripos( (string) $msg, 'Too many failed login attempts' ) ) {
			return $msg;
		}
		return '<strong>Error:</strong> The username or password is incorrect.';
	}

	// ---------------------------------------------------------------- security events
	public static function role_changed( $user_id, $role, $old_roles ) {
		if ( 'administrator' === $role && ! in_array( 'administrator', (array) $old_roles, true ) ) {
			$u = get_userdata( $user_id );
			ISigma_Changes::record( 'security', 'user-' . $user_id, 'New administrator: ' . ( $u ? $u->user_login : $user_id ), 'WordPress', null );
		}
	}

	public static function registered( $user_id ) {
		$u = get_userdata( $user_id );
		if ( $u && in_array( 'administrator', (array) $u->roles, true ) ) {
			ISigma_Changes::record( 'security', 'user-' . $user_id, 'New administrator registered: ' . $u->user_login, 'WordPress', null );
		}
	}

	private static function log( $type, $rule, $uri ) {
		$st  = get_option( 'isigma_fw_stats' );
		$st  = is_array( $st ) ? $st : array( 'days' => array(), 'recent' => array() );
		$day = gmdate( 'Y-m-d' );
		if ( ! isset( $st['days'][ $day ] ) ) {
			$st['days'][ $day ] = array( 'blocked' => 0, 'lockouts' => 0, 'rules' => array() );
		}
		if ( 'lockout' === $type ) {
			$st['days'][ $day ]['lockouts']++;
		} else {
			$st['days'][ $day ]['blocked']++;
			$st['days'][ $day ]['rules'][ $rule ] = ( isset( $st['days'][ $day ]['rules'][ $rule ] ) ? $st['days'][ $day ]['rules'][ $rule ] : 0 ) + 1;
		}
		$ip = self::ip();
		array_unshift( $st['recent'], array( 'time' => time(), 'type' => $type, 'rule' => $rule,
			'ip' => preg_replace( '/(\d+\.\d+)\.\d+\.\d+/', '$1.x.x', $ip ), 'uri' => substr( sanitize_text_field( $uri ), 0, 120 ) ) );
		$st['recent'] = array_slice( $st['recent'], 0, 30 );
		$st['days']   = array_slice( $st['days'], -30, 30, true );
		update_option( 'isigma_fw_stats', $st, false );
	}

	public static function stats() {
		$st    = get_option( 'isigma_fw_stats' );
		$st    = is_array( $st ) ? $st : array( 'days' => array(), 'recent' => array() );
		$sum   = function ( $days, $field ) use ( $st ) {
			$n = 0;
			for ( $i = 0; $i < $days; $i++ ) {
				$d = gmdate( 'Y-m-d', time() - $i * DAY_IN_SECONDS );
				$n += isset( $st['days'][ $d ][ $field ] ) ? $st['days'][ $d ][ $field ] : 0;
			}
			return $n;
		};
		$rules = array();
		foreach ( $st['days'] as $d ) {
			foreach ( $d['rules'] as $r => $n ) {
				$rules[ $r ] = ( isset( $rules[ $r ] ) ? $rules[ $r ] : 0 ) + $n;
			}
		}
		$last = get_option( 'isigma_mscan_last' );
		return array(
			'firewall'          => ISigma_Hardening::on( 'firewall' ),
			'firewall_early'    => file_exists( self::mu_path() ),
			'limit_login'       => ISigma_Hardening::on( 'limit_login' ),
			'trusted_proxy'     => self::proxy_mode(),
			'proxy_hint'        => 'none' === self::proxy_mode() ? self::proxy_hint() : null,
			'ip_allowlist'      => count( ISigma_Auth::allowlist() ),
			'blocked_24h'       => $sum( 1, 'blocked' ),
			'blocked_7d'        => $sum( 7, 'blocked' ),
			'blocked_30d'       => $sum( 30, 'blocked' ),
			'lockouts_7d'       => $sum( 7, 'lockouts' ),
			'by_rule'           => $rules,
			'recent'            => array_slice( $st['recent'], 0, 15 ),
			'last_malware_scan' => is_array( $last ) ? $last['time'] : null,
			'toggles'           => array_keys( array_filter( (array) get_option( 'isigma_toggles', array() ) ) ),
		);
	}
}
