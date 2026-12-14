<?php
/**
 * Reversible site settings the agent can switch on (each one through a playbook with
 * a restore point). Stored in the isigma_toggles option and applied on every request.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Hardening {

	/** Toggles that are written to .htaccess (Apache / LiteSpeed only). */
	const HTACCESS = array( 'gzip', 'browser_cache', 'block_directory_listing', 'security_headers' );

	/**
	 * Settings being previewed through a private ?isigma_preview=<token> link (30 minutes).
	 * Only requests carrying the token see the change; visitors see the site unchanged.
	 */
	public static function preview() {
		static $pv = null;
		if ( null === $pv ) {
			$pv = array();
			if ( ! empty( $_GET['isigma_preview'] ) ) {
				$t = get_transient( 'isigma_pv_' . preg_replace( '/[^a-z0-9]/', '', strtolower( (string) $_GET['isigma_preview'] ) ) );
				if ( is_array( $t ) ) {
					$pv = $t;
				}
			}
		}
		return $pv;
	}

	public static function create_preview( $setting, $value ) {
		$token = strtolower( wp_generate_password( 24, false, false ) );
		set_transient( 'isigma_pv_' . $token, array( $setting => (bool) $value ), 30 * MINUTE_IN_SECONDS );
		return $token;
	}

	public static function on( $name ) {
		$pv = self::preview();
		if ( array_key_exists( $name, $pv ) ) {
			return (bool) $pv[ $name ];
		}
		$t = get_option( 'isigma_toggles', array() );
		return is_array( $t ) && ! empty( $t[ $name ] );
	}

	/** Runs when the plugin file loads, before other plugins and the theme. */
	public static function early() {
		if ( self::preview() ) {
			// never cache a preview, so visitors can never receive the previewed page
			if ( ! defined( 'DONOTCACHEPAGE' ) ) {
				define( 'DONOTCACHEPAGE', true );
			}
			header( 'X-LiteSpeed-Cache-Control: no-cache' );
			header( 'Cache-Control: no-store, private' );
		}
		if ( self::on( 'disable_file_editor' ) && ! defined( 'DISALLOW_FILE_EDIT' ) ) {
			define( 'DISALLOW_FILE_EDIT', true );
		}
		if ( self::on( 'hide_errors' ) ) {
			@ini_set( 'display_errors', '0' );
		}
		if ( self::on( 'disable_xmlrpc' ) && defined( 'XMLRPC_REQUEST' ) && XMLRPC_REQUEST ) {
			status_header( 403 );
			exit( 'XML-RPC is disabled on this site.' );
		}
	}

	/**
	 * Files that follow the toggles: the uploads/.htaccess rule that stops PHP from running in uploads,
	 * and the firewall's must-use early loader. Called after every toggle, after a settings restore and
	 * once after each Connector update. Returns a list of notes (empty when everything was written).
	 */
	public static function sync_files() {
		$notes = array();
		if ( ! function_exists( 'insert_with_markers' ) ) {
			require_once ABSPATH . 'wp-admin/includes/misc.php';
		}
		$up   = wp_get_upload_dir();
		$file = trailingslashit( $up['basedir'] ) . '.htaccess';
		$on   = self::on( 'block_php_uploads' );
		$rule = $on ? array(
			'# Uploads hold images and documents only: never run PHP from here.',
			'<FilesMatch "\.(?i:php\d?|phtml|phar|pht|phps)$">',
			'  <IfModule mod_authz_core.c>',
			'    Require all denied',
			'  </IfModule>',
			'  <IfModule !mod_authz_core.c>',
			'    Order allow,deny',
			'    Deny from all',
			'  </IfModule>',
			'</FilesMatch>',
		) : array();
		if ( $on || ( file_exists( $file ) && false !== strpos( (string) @file_get_contents( $file ), '# BEGIN iSigma' ) ) ) {
			if ( ( file_exists( $file ) && ! is_writable( $file ) ) || ( ! file_exists( $file ) && ! is_writable( $up['basedir'] ) ) || ! insert_with_markers( $file, 'iSigma', $rule ) ) {
				$notes[] = 'uploads/.htaccess is not writable';
			}
			$soft = isset( $_SERVER['SERVER_SOFTWARE'] ) ? strtolower( (string) $_SERVER['SERVER_SOFTWARE'] ) : '';
			if ( $on && $soft && false === strpos( $soft, 'apache' ) && false === strpos( $soft, 'litespeed' ) ) {
				$notes[] = 'this server (' . $soft . ') ignores .htaccess: ask the host to deny *.php under wp-content/uploads';
			}
		}
		$mu = ISigma_Firewall::sync_mu_loader();
		if ( is_wp_error( $mu ) ) {
			$notes[] = 'firewall runs from the plugin (' . $mu->get_error_message() . ')';
		}
		update_option( 'isigma_synced_ver', ISIGMA_VERSION, false );
		return $notes;
	}

	public static function init() {
		if ( get_option( 'isigma_synced_ver' ) !== ISIGMA_VERSION ) {
			self::sync_files(); // first request after an update: write the loader / uploads rule for toggles already on
		}
		$pv = self::preview();
		if ( ! empty( $pv['allow_indexing'] ) ) {
			add_filter( 'pre_option_blog_public', function () {
				return '1';
			} );
		}
		if ( self::on( 'security_headers' ) || self::on( 'hide_versions' ) ) {
			add_action( 'send_headers', array( __CLASS__, 'headers' ) );
		}
		if ( self::on( 'disable_xmlrpc' ) ) {
			add_filter( 'xmlrpc_enabled', '__return_false' );
			add_filter( 'xmlrpc_methods', '__return_empty_array' );
			add_filter( 'wp_headers', function ( $h ) {
				unset( $h['X-Pingback'] );
				return $h;
			} );
			remove_action( 'wp_head', 'rsd_link' );
		}
		if ( self::on( 'block_user_enumeration' ) ) {
			add_filter( 'rest_endpoints', array( __CLASS__, 'hide_users_endpoint' ) );
			add_action( 'template_redirect', array( __CLASS__, 'block_author_scan' ), 1 );
			add_filter( 'oembed_response_data', function ( $d ) {
				unset( $d['author_name'], $d['author_url'] );
				return $d;
			} );
			add_filter( 'wp_sitemaps_add_provider', function ( $p, $name ) {
				return 'users' === $name ? false : $p;
			}, 10, 2 );
		}
		if ( self::on( 'hide_versions' ) ) {
			remove_action( 'wp_head', 'wp_generator' );
			add_filter( 'the_generator', '__return_empty_string' );
			add_filter( 'style_loader_src', array( __CLASS__, 'strip_core_ver' ), 9999 );
			add_filter( 'script_loader_src', array( __CLASS__, 'strip_core_ver' ), 9999 );
		}
		if ( self::on( 'force_https_redirect' ) ) {
			add_action( 'template_redirect', function () {
				if ( ! is_ssl() && ! is_admin() && ! wp_doing_cron() ) {
					wp_safe_redirect( 'https://' . $_SERVER['HTTP_HOST'] . $_SERVER['REQUEST_URI'], 301 );
					exit;
				}
			}, 0 );
		}
		if ( self::on( 'force_https_content' ) ) {
			add_action( 'template_redirect', function () {
				if ( is_ssl() ) {
					ob_start( array( __CLASS__, 'https_buffer' ) );
				}
			}, 1 );
		}
		if ( self::on( 'lazy_load_media' ) ) {
			add_filter( 'wp_lazy_loading_enabled', '__return_true' );
			add_filter( 'the_content', array( __CLASS__, 'lazy' ), 99 );
			add_filter( 'widget_text', array( __CLASS__, 'lazy' ), 99 );
		}
		if ( self::on( 'remove_emoji' ) ) {
			remove_action( 'wp_head', 'print_emoji_detection_script', 7 );
			remove_action( 'wp_print_styles', 'print_emoji_styles' );
			remove_action( 'admin_print_scripts', 'print_emoji_detection_script' );
			remove_action( 'admin_print_styles', 'print_emoji_styles' );
			add_filter( 'emoji_svg_url', '__return_false' );
		}
		if ( self::on( 'enable_sitemap' ) ) {
			add_filter( 'wp_sitemaps_enabled', '__return_true' );
		}
		if ( self::on( 'seo_basics' ) ) {
			add_action( 'wp_head', array( __CLASS__, 'seo_tags' ), 2 );
		}
		if ( self::on( 'defer_js' ) ) {
			add_filter( 'script_loader_tag', array( __CLASS__, 'defer' ), 10, 3 );
		}
	}

	public static function headers() {
		if ( self::on( 'security_headers' ) && ! headers_sent() ) {
			header( 'X-Content-Type-Options: nosniff' );
			header( 'X-Frame-Options: SAMEORIGIN' );
			header( 'Referrer-Policy: strict-origin-when-cross-origin' );
			header( 'Permissions-Policy: camera=(), microphone=(), geolocation=(), interest-cohort=()' );
			if ( is_ssl() ) {
				header( 'Strict-Transport-Security: max-age=31536000' );
			}
		}
		if ( self::on( 'hide_versions' ) && function_exists( 'header_remove' ) ) {
			header_remove( 'X-Powered-By' );
		}
	}

	public static function hide_users_endpoint( $endpoints ) {
		if ( ! is_user_logged_in() ) {
			unset( $endpoints['/wp/v2/users'], $endpoints['/wp/v2/users/(?P<id>[\d]+)'] );
		}
		return $endpoints;
	}

	public static function block_author_scan() {
		if ( is_user_logged_in() ) {
			return;
		}
		if ( is_author() || isset( $_GET['author'] ) ) {
			wp_safe_redirect( home_url( '/' ), 301 );
			exit;
		}
	}

	public static function strip_core_ver( $src ) {
		$v = get_bloginfo( 'version' );
		return ( $src && false !== strpos( $src, 'ver=' . $v ) ) ? remove_query_arg( 'ver', $src ) : $src;
	}

	public static function https_buffer( $html ) {
		$host = wp_parse_url( home_url(), PHP_URL_HOST );
		return str_replace( array( 'http://' . $host, 'http:\/\/' . $host ), array( 'https://' . $host, 'https:\/\/' . $host ), $html );
	}

	public static function lazy( $html ) {
		if ( ! is_string( $html ) || '' === $html ) {
			return $html;
		}
		return preg_replace( '/<(img|iframe)(?![^>]*\bloading=)([^>]*)>/i', '<$1 loading="lazy"$2>', $html );
	}

	public static function defer( $tag, $handle, $src ) {
		if ( is_admin() || false !== strpos( $tag, ' defer' ) || false !== strpos( $tag, ' async' ) ) {
			return $tag;
		}
		if ( in_array( $handle, array( 'jquery', 'jquery-core', 'jquery-migrate' ), true ) ) {
			return $tag;
		}
		return str_replace( ' src=', ' defer src=', $tag );
	}

	public static function seo_plugin_active() {
		return defined( 'WPSEO_VERSION' ) || defined( 'RANK_MATH_VERSION' ) || defined( 'AIOSEO_VERSION' ) || defined( 'SEOPRESS_VERSION' ) || defined( 'THE_SEO_FRAMEWORK_VERSION' );
	}

	public static function seo_tags() {
		if ( self::seo_plugin_active() ) {
			return;
		}
		$desc  = '';
		$title = wp_get_document_title();
		$url   = is_singular() ? get_permalink() : home_url( add_query_arg( array() ) );
		$img   = '';
		if ( is_singular() ) {
			$post = get_queried_object();
			$desc = has_excerpt( $post ) ? get_the_excerpt( $post ) : wp_trim_words( wp_strip_all_tags( strip_shortcodes( $post->post_content ) ), 28, '…' );
			if ( has_post_thumbnail( $post ) ) {
				$img = get_the_post_thumbnail_url( $post, 'large' );
			}
		}
		if ( ! $desc || is_front_page() ) {
			$desc = $desc ? $desc : get_bloginfo( 'description' );
		}
		$desc = trim( preg_replace( '/\s+/', ' ', $desc ) );
		if ( $desc ) {
			printf( "<meta name=\"description\" content=\"%s\" />\n", esc_attr( mb_substr( $desc, 0, 160 ) ) );
			printf( "<meta property=\"og:description\" content=\"%s\" />\n", esc_attr( mb_substr( $desc, 0, 200 ) ) );
		}
		if ( is_front_page() ) {
			printf( "<link rel=\"canonical\" href=\"%s\" />\n", esc_url( home_url( '/' ) ) );
		}
		printf( "<meta property=\"og:title\" content=\"%s\" />\n", esc_attr( $title ) );
		printf( "<meta property=\"og:url\" content=\"%s\" />\n", esc_url( $url ) );
		printf( "<meta property=\"og:type\" content=\"%s\" />\n", is_singular( 'post' ) ? 'article' : 'website' );
		printf( "<meta property=\"og:site_name\" content=\"%s\" />\n", esc_attr( get_bloginfo( 'name' ) ) );
		if ( $img ) {
			printf( "<meta property=\"og:image\" content=\"%s\" />\n", esc_url( $img ) );
		}
		echo "<meta name=\"twitter:card\" content=\"summary_large_image\" />\n";
	}

	/** Rebuild the iSigma block in .htaccess from the current toggles. */
	public static function write_htaccess() {
		$file = ABSPATH . '.htaccess';
		$soft = isset( $_SERVER['SERVER_SOFTWARE'] ) ? strtolower( $_SERVER['SERVER_SOFTWARE'] ) : '';
		if ( false === strpos( $soft, 'apache' ) && false === strpos( $soft, 'litespeed' ) ) {
			return new WP_Error( 'isigma_no_htaccess', 'This server does not use .htaccess (' . $soft . '). Ask the host to enable this at server level.' );
		}
		if ( ( file_exists( $file ) && ! is_writable( $file ) ) || ( ! file_exists( $file ) && ! is_writable( ABSPATH ) ) ) {
			return new WP_Error( 'isigma_htaccess_ro', '.htaccess is not writable.' );
		}
		$l = array();
		if ( self::on( 'block_directory_listing' ) ) {
			$l[] = 'Options -Indexes';
		}
		if ( self::on( 'security_headers' ) ) {
			$l[] = '<IfModule mod_headers.c>';
			$l[] = '  Header always set X-Content-Type-Options "nosniff"';
			$l[] = '  Header always set X-Frame-Options "SAMEORIGIN"';
			$l[] = '  Header always set Referrer-Policy "strict-origin-when-cross-origin"';
			$l[] = '  Header always set Permissions-Policy "camera=(), microphone=(), geolocation=()"';
			$l[] = '  Header always set Strict-Transport-Security "max-age=31536000" env=HTTPS';
			$l[] = '</IfModule>';
		}
		if ( self::on( 'gzip' ) ) {
			$l[] = '<IfModule mod_deflate.c>';
			$l[] = '  AddOutputFilterByType DEFLATE text/html text/plain text/css text/xml application/javascript application/json application/xml image/svg+xml';
			$l[] = '</IfModule>';
		}
		if ( self::on( 'browser_cache' ) ) {
			$l[] = '<IfModule mod_expires.c>';
			$l[] = '  ExpiresActive On';
			$l[] = '  ExpiresByType image/jpeg "access plus 1 year"';
			$l[] = '  ExpiresByType image/png "access plus 1 year"';
			$l[] = '  ExpiresByType image/webp "access plus 1 year"';
			$l[] = '  ExpiresByType image/avif "access plus 1 year"';
			$l[] = '  ExpiresByType image/svg+xml "access plus 1 year"';
			$l[] = '  ExpiresByType font/woff2 "access plus 1 year"';
			$l[] = '  ExpiresByType text/css "access plus 1 month"';
			$l[] = '  ExpiresByType application/javascript "access plus 1 month"';
			$l[] = '</IfModule>';
		}
		if ( ! function_exists( 'insert_with_markers' ) ) {
			require_once ABSPATH . 'wp-admin/includes/misc.php';
		}
		return insert_with_markers( $file, 'iSigma', $l ) ? true : new WP_Error( 'isigma_htaccess_write', 'Could not write .htaccess.' );
	}
}
