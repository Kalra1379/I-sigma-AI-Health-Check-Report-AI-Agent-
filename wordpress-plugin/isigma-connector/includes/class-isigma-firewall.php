<?php
/**
 * Lightweight application firewall and login protection (Wordfence-style), each switched on
 * through a reversible iSigma setting:
 *   firewall     blocks requests carrying SQL injection, XSS, path traversal, code injection or
 *                known attack-tool signatures (logged-in editors and admins are never blocked)
 *   limit_login  locks an IP for 30 minutes after 5 failed logins in 15 minutes
 * Also records security events (new administrators) for the iSigma security center.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Firewall {

	const MAX_FAILS = 5;
	const WINDOW    = 900;
	const LOCK      = 1800;

	public static function rules() {
		return array(
			'sql_injection'  => '/(union(\s|\/\*.*?\*\/|%20)+(all(\s|%20)+)?select|select.{1,80}from.{1,80}information_schema|\bsleep\s*\(\s*\d+\s*\)|benchmark\s*\(\s*\d+|\b(or|and)\s+[\'"]?\d+[\'"]?\s*=\s*[\'"]?\d+[\'"]?\s*(--|#|\/\*))/i',
			'xss'            => '/(<script\b|javascript\s*:|<[a-z]+[^>]*\bon(error|load|mouseover|focus)\s*=|<svg[^>]*\bon\w+\s*=|<iframe\b)/i',
			'path_traversal' => '/(\.\.\/|\.\.\\\\|%2e%2e%2f|\/etc\/passwd|\/proc\/self\/environ|php:\/\/(input|filter)|data:\/\/text|expect:\/\/|phar:\/\/)/i',
			'code_injection' => '/(\bbase64_decode\s*\(|\beval\s*\(|\bsystem\s*\(|\bshell_exec\s*\(|\bpassthru\s*\(|`\s*(wget|curl)\s|\$\{jndi:)/i',
			'attack_tool'    => '/(sqlmap|nikto|masscan|zgrab|acunetix|nessus|dirbuster|wpscan|nuclei|havij|fimap)/i',
		);
	}

	public static function init() {
		if ( ISigma_Hardening::on( 'firewall' ) ) {
			add_action( 'init', array( __CLASS__, 'inspect' ), 0 );
		}
		if ( ISigma_Hardening::on( 'limit_login' ) ) {
			add_filter( 'authenticate', array( __CLASS__, 'gate' ), 30, 1 );
			add_action( 'wp_login_failed', array( __CLASS__, 'failed' ) );
			add_action( 'wp_login', array( __CLASS__, 'success' ) );
		}
		add_action( 'set_user_role', array( __CLASS__, 'role_changed' ), 10, 3 );
		add_action( 'user_register', array( __CLASS__, 'registered' ) );
	}

	public static function ip() {
		foreach ( array( 'HTTP_CF_CONNECTING_IP', 'HTTP_X_REAL_IP', 'HTTP_X_FORWARDED_FOR', 'REMOTE_ADDR' ) as $h ) {
			if ( ! empty( $_SERVER[ $h ] ) ) {
				$ip = trim( explode( ',', $_SERVER[ $h ] )[0] );
				if ( filter_var( $ip, FILTER_VALIDATE_IP ) ) {
					return $ip;
				}
			}
		}
		return '0.0.0.0';
	}

	public static function inspect() {
		if ( ( defined( 'WP_CLI' ) && WP_CLI ) || ( is_user_logged_in() && current_user_can( 'edit_posts' ) ) ) {
			return;
		}
		$uri = isset( $_SERVER['REQUEST_URI'] ) ? (string) $_SERVER['REQUEST_URI'] : '';
		if ( false !== strpos( $uri, '/isigma/v1/' ) ) {
			return; // signed iSigma calls are authenticated separately
		}
		$parts = array( 'uri' => rawurldecode( $uri ), 'query' => wp_json_encode( $_GET ) );
		if ( ! empty( $_POST ) ) {
			$parts['post'] = substr( http_build_query( $_POST ), 0, 20000 );
		}
		$ua = isset( $_SERVER['HTTP_USER_AGENT'] ) ? (string) $_SERVER['HTTP_USER_AGENT'] : '';
		foreach ( self::rules() as $rule => $rx ) {
			$hay = 'attack_tool' === $rule ? $ua : implode( "\n", $parts );
			if ( preg_match( $rx, $hay ) ) {
				self::log( 'blocked', $rule, $uri );
				status_header( 403 );
				nocache_headers();
				header( 'Content-Type: text/plain; charset=utf-8' );
				exit( 'Blocked by the site firewall. If this was a mistake, contact the site owner.' );
			}
		}
	}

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
			self::log( 'lockout', 'login', 'wp-login.php' );
		}
		set_transient( self::key(), $d, self::LOCK + self::WINDOW );
	}

	public static function success() {
		delete_transient( self::key() );
	}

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
			'firewall'       => ISigma_Hardening::on( 'firewall' ),
			'limit_login'    => ISigma_Hardening::on( 'limit_login' ),
			'blocked_24h'    => $sum( 1, 'blocked' ),
			'blocked_7d'     => $sum( 7, 'blocked' ),
			'blocked_30d'    => $sum( 30, 'blocked' ),
			'lockouts_7d'    => $sum( 7, 'lockouts' ),
			'by_rule'        => $rules,
			'recent'         => array_slice( $st['recent'], 0, 15 ),
			'last_malware_scan' => is_array( $last ) ? $last['time'] : null,
			'toggles'        => array_keys( array_filter( (array) get_option( 'isigma_toggles', array() ) ) ),
		);
	}
}
