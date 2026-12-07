<?php
/**
 * Inventory (core, plugins, themes, updates) and internal health signals that cannot be
 * seen from outside: PHP version, debug settings, admin accounts, database bloat, cron.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Inventory {

	public static function load_admin() {
		require_once ABSPATH . 'wp-admin/includes/plugin.php';
		require_once ABSPATH . 'wp-admin/includes/update.php';
		require_once ABSPATH . 'wp-admin/includes/theme.php';
		require_once ABSPATH . 'wp-admin/includes/file.php';
		require_once ABSPATH . 'wp-admin/includes/misc.php';
	}

	public static function slug( $file ) {
		$d = dirname( $file );
		return '.' === $d ? basename( $file, '.php' ) : $d;
	}

	public static function get( $refresh = false ) {
		self::load_admin();
		if ( $refresh ) {
			delete_site_transient( 'update_plugins' );
			delete_site_transient( 'update_themes' );
			wp_update_plugins();
			wp_update_themes();
			wp_version_check( array(), true );
		}
		$pu      = get_site_transient( 'update_plugins' );
		$tu      = get_site_transient( 'update_themes' );
		$auto    = (array) get_site_option( 'auto_update_plugins', array() );
		$plugins = array();
		foreach ( get_plugins() as $file => $p ) {
			$upd       = ( $pu && isset( $pu->response[ $file ] ) ) ? $pu->response[ $file ]->new_version : null;
			$plugins[] = array(
				'file'         => $file,
				'slug'         => self::slug( $file ),
				'name'         => $p['Name'],
				'version'      => $p['Version'],
				'author'       => wp_strip_all_tags( $p['Author'] ),
				'active'       => is_plugin_active( $file ),
				'network'      => is_multisite() && is_plugin_active_for_network( $file ),
				'update'       => $upd,
				'auto_update'  => in_array( $file, $auto, true ),
				'requires_php' => isset( $p['RequiresPHP'] ) ? $p['RequiresPHP'] : '',
			);
		}
		foreach ( get_mu_plugins() as $file => $p ) {
			$plugins[] = array( 'file' => $file, 'slug' => self::slug( $file ), 'name' => $p['Name'], 'version' => $p['Version'],
				'active' => true, 'must_use' => true, 'update' => null );
		}
		$themes = array();
		$active = get_stylesheet();
		foreach ( wp_get_themes() as $stylesheet => $t ) {
			$themes[] = array(
				'stylesheet' => $stylesheet,
				'name'       => $t->get( 'Name' ),
				'version'    => $t->get( 'Version' ),
				'active'     => $stylesheet === $active,
				'template'   => $t->get_template(),
				'is_parent'  => get_template() === $stylesheet && $stylesheet !== $active,
				'update'     => ( $tu && isset( $tu->response[ $stylesheet ] ) ) ? $tu->response[ $stylesheet ]['new_version'] : null,
			);
		}
		$core_update = null;
		foreach ( (array) get_core_updates() as $u ) {
			if ( isset( $u->response ) && 'upgrade' === $u->response ) {
				$core_update = array( 'version' => $u->current );
				break;
			}
		}
		return array(
			'core'    => array( 'version' => get_bloginfo( 'version' ), 'update' => $core_update ),
			'plugins' => $plugins,
			'themes'  => $themes,
			'health'  => self::health(),
		);
	}

	public static function health() {
		global $wpdb;
		$admins = get_users( array( 'role' => 'administrator', 'fields' => array( 'user_login' ), 'number' => 50 ) );
		$auto   = (int) $wpdb->get_var( "SELECT SUM(LENGTH(option_value)) FROM {$wpdb->options} WHERE autoload IN ('yes','on','auto-on','auto')" );
		$exp    = (int) $wpdb->get_var( $wpdb->prepare( "SELECT COUNT(*) FROM {$wpdb->options} WHERE option_name LIKE %s AND option_value < %d", $wpdb->esc_like( '_transient_timeout_' ) . '%', time() ) );
		$overdue = 0;
		$cron    = function_exists( '_get_cron_array' ) ? _get_cron_array() : array();
		foreach ( (array) $cron as $ts => $hooks ) {
			if ( $ts < time() - 3600 ) {
				$overdue += count( (array) $hooks );
			}
		}
		$log        = WP_CONTENT_DIR . '/debug.log';
		$log_public = false;
		if ( file_exists( $log ) && filesize( $log ) > 0 ) {
			$r          = wp_remote_head( content_url( 'debug.log' ), array( 'timeout' => 5, 'sslverify' => false ) );
			$log_public = ! is_wp_error( $r ) && 200 === wp_remote_retrieve_response_code( $r );
		}
		$free = function_exists( 'disk_free_space' ) ? @disk_free_space( ABSPATH ) : false;
		return array(
			'php_version'        => PHP_VERSION,
			'mysql_version'      => $wpdb->db_version(),
			'memory_limit'       => WP_MEMORY_LIMIT,
			'multisite'          => is_multisite(),
			'debug'              => defined( 'WP_DEBUG' ) && WP_DEBUG,
			'debug_display'      => defined( 'WP_DEBUG' ) && WP_DEBUG && ( ! defined( 'WP_DEBUG_DISPLAY' ) || WP_DEBUG_DISPLAY ) && '0' !== ini_get( 'display_errors' ),
			'debug_log_public'   => $log_public,
			'file_edit_enabled'  => ! ( defined( 'DISALLOW_FILE_EDIT' ) && DISALLOW_FILE_EDIT ),
			'users_can_register' => (bool) get_option( 'users_can_register' ),
			'default_role'       => get_option( 'default_role' ),
			'admin_users'        => wp_list_pluck( $admins, 'user_login' ),
			'autoload_kb'        => (int) round( $auto / 1024 ),
			'expired_transients' => $exp,
			'cron_overdue'       => $overdue,
			'disk_free_mb'       => false === $free ? null : (int) round( $free / 1048576 ),
			'https_home'         => 0 === strpos( home_url(), 'https://' ),
			'blog_public'        => (bool) get_option( 'blog_public' ),
			'filesystem_method'  => function_exists( 'get_filesystem_method' ) ? get_filesystem_method() : 'unknown',
			'server'             => isset( $_SERVER['SERVER_SOFTWARE'] ) ? sanitize_text_field( $_SERVER['SERVER_SOFTWARE'] ) : '',
			'toggles'            => get_option( 'isigma_toggles', array() ),
		);
	}
}
