<?php
/**
 * Allowlisted playbooks. This is the only code that changes the site. The platform
 * can ask for one of these by name with parameters; there is no way to run arbitrary
 * PHP, SQL or shell commands through the Connector.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Playbooks {

	/** Files that may be moved to quarantine (exact relative paths only: no traversal possible). */
	const QUARANTINE = array( 'readme.html', 'license.txt', 'wp-content/debug.log', 'wp-config.php.bak', 'wp-config.php~',
		'wp-config.old', 'backup.zip', 'backup.sql', 'database.sql', 'phpinfo.php', 'info.php', '.env' );

	const TOGGLES = array( 'security_headers', 'disable_xmlrpc', 'block_user_enumeration', 'hide_versions',
		'disable_file_editor', 'hide_errors', 'safe_default_role', 'force_https_content', 'force_https_redirect',
		'block_directory_listing', 'lazy_load_media', 'browser_cache', 'gzip', 'remove_emoji', 'seo_basics',
		'enable_sitemap', 'defer_js', 'allow_indexing', 'firewall', 'limit_login', 'block_php_uploads' );

	public static function run( $playbook, $p ) {
		if ( '1' !== (string) get_option( 'isigma_writes_allowed', '0' ) ) {
			return self::fail( 'Fixes are switched off. Turn on “Allow iSigma to apply fixes” in WP Admin → Settings → iSigma Connector.' );
		}
		@set_time_limit( 300 );
		ISigma_Auth::as_admin();
		ISigma_Inventory::load_admin();
		$p = is_array( $p ) ? $p : array();
		switch ( $playbook ) {
			case 'update_plugin':
				return self::update_plugin( $p );
			case 'update_theme':
				return self::update_theme( $p );
			case 'update_core':
				return self::update_core( $p );
			case 'delete_plugin':
				return self::delete_plugin( $p );
			case 'delete_theme':
				return self::delete_theme( $p );
			case 'deactivate_plugin':
				return self::deactivate_plugin( $p );
			case 'toggle':
				return self::toggle( $p );
			case 'clear_cache':
				return self::clear_cache();
			case 'cleanup_database':
				return self::cleanup_database();
			case 'delete_file':
				return self::quarantine( $p );
			case 'fill_missing_alt':
				return self::fill_alt();
			case 'quarantine_file':
				return self::quarantine_flagged( $p );
			case 'repair_core_file':
				return self::repair_core_file( $p );
			case 'reinstall_plugin':
				return self::reinstall_plugin( $p );
			case 'ui_patch':
				return self::ui_patch( $p );
			case 'db_cleanup':
				return ISigma_Database::cleanup( $p );
			case 'db_optimize_tables':
				return ISigma_Database::optimize_tables( $p );
			case 'db_autoload_off':
				return ISigma_Database::autoload_off( $p );
			case 'db_archive_tables':
				return ISigma_Database::archive_tables( $p );
			case 'db_convert_innodb':
				return ISigma_Database::convert_innodb( $p );
			case 'optimize_images':
				return ISigma_Integrations::optimize_images( $p );
		}
		return self::fail( 'Unknown playbook: ' . sanitize_key( $playbook ) );
	}

	private static function fail( $msg ) {
		return array( 'ok' => false, 'message' => $msg );
	}

	private static function ok( $msg, $rp = null, $extra = array() ) {
		return array_merge( array( 'ok' => true, 'message' => $msg, 'restore_point' => $rp ? $rp['id'] : null ), $extra );
	}

	private static function plugin_file( $p ) {
		$all = get_plugins();
		if ( ! empty( $p['file'] ) && isset( $all[ $p['file'] ] ) ) {
			return $p['file'];
		}
		foreach ( array_keys( $all ) as $f ) {
			if ( ! empty( $p['slug'] ) && ISigma_Inventory::slug( $f ) === $p['slug'] ) {
				return $f;
			}
		}
		return null;
	}

	private static function fs_ready() {
		if ( ! WP_Filesystem() ) {
			return self::fail( 'WordPress cannot write files directly on this server (filesystem method: ' . get_filesystem_method() . '). Add define(\'FS_METHOD\', \'direct\'); to wp-config.php or ask the host.' );
		}
		return true;
	}

	private static function upgrader_errors( $skin ) {
		$m = method_exists( $skin, 'get_error_messages' ) ? $skin->get_error_messages() : '';
		return $m ? $m : 'The update did not complete.';
	}

	/** Explain why WordPress itself offers no update, so the owner knows what to do. */
	private static function why_no_update( $file ) {
		$slug = ISigma_Inventory::slug( $file );
		$all  = get_plugins();
		$cur  = isset( $all[ $file ] ) ? $all[ $file ]['Version'] : '0';
		require_once ABSPATH . 'wp-admin/includes/plugin-install.php';
		$info = plugins_api( 'plugin_information', array( 'slug' => $slug, 'fields' => array( 'sections' => false, 'versions' => false ) ) );
		if ( is_wp_error( $info ) || empty( $info->version ) ) {
			return 'it is not on WordPress.org, so it only updates with an active licence. Activate the licence in the plugin settings, then retry.';
		}
		if ( ! empty( $info->requires_php ) && version_compare( PHP_VERSION, $info->requires_php, '<' ) ) {
			return 'version ' . $info->version . ' needs PHP ' . $info->requires_php . ' and this server runs PHP ' . PHP_VERSION . '. Upgrade PHP in the hosting panel first.';
		}
		if ( ! empty( $info->requires ) && version_compare( get_bloginfo( 'version' ), $info->requires, '<' ) ) {
			return 'version ' . $info->version . ' needs WordPress ' . $info->requires . '. Update WordPress first.';
		}
		if ( version_compare( $info->version, $cur, '<=' ) ) {
			return 'version ' . $cur . ' is already the latest.';
		}
		return 'WordPress.org has ' . $info->version . ' but this site does not offer it: a plugin, the host or a setting (for example DISALLOW_FILE_MODS or an update manager) blocks updates for it.';
	}

	// ------------------------------------------------------------ plugins
	private static function update_plugin( $p ) {
		$file = self::plugin_file( $p );
		if ( ! $file ) {
			return self::fail( 'Plugin not found: ' . sanitize_text_field( isset( $p['slug'] ) ? $p['slug'] : '' ) );
		}
		$fs = self::fs_ready();
		if ( true !== $fs ) {
			return $fs;
		}
		wp_update_plugins();
		$u = get_site_transient( 'update_plugins' );
		if ( ! $u || empty( $u->response[ $file ] ) ) {
			return self::fail( 'WordPress offers no update for ' . $file . ': ' . self::why_no_update( $file ) );
		}
		$before = get_plugins()[ $file ]['Version'];
		$rp     = ISigma_Backup::snapshot_component( 'plugin', $file, 'plugin ' . ISigma_Inventory::slug( $file ) . ' ' . $before );
		if ( is_wp_error( $rp ) ) {
			return self::fail( $rp->get_error_message() );
		}
		$was_active                 = is_plugin_active( $file );
		ISigma_Changes::$skip       = true;
		ISigma_Changes::$current_rp = $rp;
		require_once ABSPATH . 'wp-admin/includes/class-wp-upgrader.php';
		$skin     = new WP_Ajax_Upgrader_Skin();
		$upgrader = new Plugin_Upgrader( $skin );
		$res      = $upgrader->bulk_upgrade( array( $file ) );
		ISigma_Changes::$skip       = false;
		ISigma_Changes::$current_rp = null;
		if ( is_wp_error( $skin->result ) || empty( $res[ $file ] ) || is_wp_error( $res[ $file ] ) ) {
			ISigma_Backup::restore( $rp['id'] );
			return self::fail( 'Update failed and the previous version was restored: ' . self::upgrader_errors( $skin ) );
		}
		wp_clean_plugins_cache( true );
		if ( $was_active && ! is_plugin_active( $file ) ) {
			$act = activate_plugin( $file, '', false, true );
			if ( is_wp_error( $act ) ) {
				ISigma_Backup::restore( $rp['id'] );
				return self::fail( 'The new version could not be activated (' . $act->get_error_message() . '); the previous version was restored.' );
			}
		}
		$after = get_plugins()[ $file ]['Version'];
		ISigma_Backup::update( $rp['id'], array( 'label' => get_plugins()[ $file ]['Name'] . " {$before} → {$after}" ) );
		return self::ok( "Updated {$file} from {$before} to {$after}.", $rp, array( 'from' => $before, 'to' => $after ) );
	}

	private static function delete_plugin( $p ) {
		$file = self::plugin_file( $p );
		if ( ! $file ) {
			return self::fail( 'Plugin not found.' );
		}
		if ( is_plugin_active( $file ) || ( is_multisite() && is_plugin_active_for_network( $file ) ) ) {
			return self::fail( 'Refused: the plugin is active. Only unused (inactive) plugins are removed automatically.' );
		}
		if ( plugin_basename( ISIGMA_FILE ) === $file ) {
			return self::fail( 'Refused: iSigma does not remove itself.' );
		}
		$fs = self::fs_ready();
		if ( true !== $fs ) {
			return $fs;
		}
		$rp = ISigma_Backup::snapshot_component( 'plugin', $file, 'removed plugin ' . ISigma_Inventory::slug( $file ) );
		if ( is_wp_error( $rp ) ) {
			return self::fail( $rp->get_error_message() );
		}
		$r = delete_plugins( array( $file ) );
		if ( is_wp_error( $r ) || ! $r ) {
			return self::fail( 'Could not delete: ' . ( is_wp_error( $r ) ? $r->get_error_message() : 'unknown error' ) );
		}
		return self::ok( "Backed up and removed unused plugin {$file}.", $rp );
	}

	private static function deactivate_plugin( $p ) {
		$file = self::plugin_file( $p );
		if ( ! $file ) {
			return self::fail( 'Plugin not found.' );
		}
		if ( plugin_basename( ISIGMA_FILE ) === $file ) {
			return self::fail( 'Refused: iSigma does not deactivate itself.' );
		}
		$rp = ISigma_Backup::snapshot_settings( 'active plugins before deactivating ' . ISigma_Inventory::slug( $file ), array( 'active_plugins' ) );
		deactivate_plugins( $file, true );
		return self::ok( "Deactivated {$file}.", $rp );
	}

	// ------------------------------------------------------------ themes
	private static function update_theme( $p ) {
		$st = isset( $p['slug'] ) ? preg_replace( '/[^A-Za-z0-9_\-.]/', '', (string) $p['slug'] ) : '';
		$t  = wp_get_theme( $st );
		if ( ! $st || ! $t->exists() ) {
			return self::fail( 'Theme not found.' );
		}
		$fs = self::fs_ready();
		if ( true !== $fs ) {
			return $fs;
		}
		wp_update_themes();
		$u = get_site_transient( 'update_themes' );
		if ( ! $u || empty( $u->response[ $st ] ) ) {
			return self::fail( 'No update is available for theme ' . $st . '.' );
		}
		$before = $t->get( 'Version' );
		$rp     = ISigma_Backup::snapshot_component( 'theme', $st, "theme {$st} {$before}" );
		if ( is_wp_error( $rp ) ) {
			return self::fail( $rp->get_error_message() );
		}
		ISigma_Changes::$skip       = true;
		ISigma_Changes::$current_rp = $rp;
		require_once ABSPATH . 'wp-admin/includes/class-wp-upgrader.php';
		$skin = new WP_Ajax_Upgrader_Skin();
		$res  = ( new Theme_Upgrader( $skin ) )->bulk_upgrade( array( $st ) );
		ISigma_Changes::$skip       = false;
		ISigma_Changes::$current_rp = null;
		if ( is_wp_error( $skin->result ) || empty( $res[ $st ] ) || is_wp_error( $res[ $st ] ) ) {
			ISigma_Backup::restore( $rp['id'] );
			return self::fail( 'Theme update failed and the previous version was restored: ' . self::upgrader_errors( $skin ) );
		}
		wp_clean_themes_cache();
		$after = wp_get_theme( $st )->get( 'Version' );
		ISigma_Backup::update( $rp['id'], array( 'label' => "theme {$st} {$before} → {$after}" ) );
		return self::ok( "Updated theme {$st} from {$before} to {$after}.", $rp, array( 'from' => $before, 'to' => $after ) );
	}

	private static function delete_theme( $p ) {
		$st = isset( $p['slug'] ) ? preg_replace( '/[^A-Za-z0-9_\-.]/', '', (string) $p['slug'] ) : '';
		$t  = wp_get_theme( $st );
		if ( ! $st || ! $t->exists() ) {
			return self::fail( 'Theme not found.' );
		}
		if ( get_stylesheet() === $st || get_template() === $st ) {
			return self::fail( 'Refused: this theme (or its parent) is in use.' );
		}
		$fs = self::fs_ready();
		if ( true !== $fs ) {
			return $fs;
		}
		$rp = ISigma_Backup::snapshot_component( 'theme', $st, "removed theme {$st}" );
		if ( is_wp_error( $rp ) ) {
			return self::fail( $rp->get_error_message() );
		}
		$r = delete_theme( $st );
		if ( is_wp_error( $r ) || ! $r ) {
			return self::fail( 'Could not delete theme ' . $st . '.' );
		}
		return self::ok( "Backed up and removed unused theme {$st}.", $rp );
	}

	// ------------------------------------------------------------ core
	private static function update_core( $p ) {
		$fs = self::fs_ready();
		if ( true !== $fs ) {
			return $fs;
		}
		wp_version_check( array(), true );
		$offer = null;
		foreach ( (array) get_core_updates() as $u ) {
			if ( isset( $u->response ) && 'upgrade' === $u->response ) {
				$offer = $u;
				break;
			}
		}
		if ( ! $offer ) {
			return self::fail( 'WordPress is already up to date.' );
		}
		$before = get_bloginfo( 'version' );
		$rp     = ISigma_Backup::create( 'core', "WordPress {$before} → {$offer->current}", array( 'version' => $before ) );
		require_once ABSPATH . 'wp-admin/includes/class-wp-upgrader.php';
		$skin = new WP_Ajax_Upgrader_Skin();
		$r    = ( new Core_Upgrader( $skin ) )->upgrade( $offer );
		if ( is_wp_error( $r ) ) {
			return self::fail( 'Core update failed: ' . $r->get_error_message() );
		}
		return self::ok( "WordPress updated from {$before} to {$r}.", $rp, array( 'from' => $before, 'to' => $r ) );
	}

	// ------------------------------------------------------------ settings
	private static function toggle( $p ) {
		$name  = isset( $p['setting'] ) ? sanitize_key( $p['setting'] ) : '';
		$value = ! empty( $p['value'] );
		if ( ! in_array( $name, self::TOGGLES, true ) ) {
			return self::fail( 'Unknown setting: ' . $name );
		}
		$options = array( 'isigma_toggles' );
		if ( 'safe_default_role' === $name ) {
			$options[] = 'default_role';
		}
		if ( 'allow_indexing' === $name ) {
			$options[] = 'blog_public';
		}
		$ht = in_array( $name, ISigma_Hardening::HTACCESS, true );
		$rp = ISigma_Backup::snapshot_settings( "setting {$name} before change", $options, $ht );

		$t          = (array) get_option( 'isigma_toggles', array() );
		$t[ $name ] = $value;
		update_option( 'isigma_toggles', $t );
		if ( 'safe_default_role' === $name && $value ) {
			update_option( 'default_role', 'subscriber' );
		}
		if ( 'allow_indexing' === $name ) {
			update_option( 'blog_public', $value ? '1' : '0' );
		}
		$note  = '';
		$notes = ISigma_Hardening::sync_files();
		if ( $notes && in_array( $name, array( 'firewall', 'block_php_uploads' ), true ) ) {
			$note = ' (' . implode( '; ', $notes ) . ')';
		}
		if ( $ht ) {
			$w = ISigma_Hardening::write_htaccess();
			if ( is_wp_error( $w ) ) {
				$note = ' (.htaccess not changed: ' . $w->get_error_message() . ' PHP-level protection is active.)';
			}
		}
		return self::ok( ( $value ? 'Turned on ' : 'Turned off ' ) . str_replace( '_', ' ', $name ) . '.' . $note, $rp );
	}

	// ------------------------------------------------------------ maintenance
	public static function clear_cache() {
		$done = array();
		wp_cache_flush();
		$done[] = 'object cache';
		if ( has_action( 'litespeed_purge_all' ) || defined( 'LSCWP_V' ) ) {
			do_action( 'litespeed_purge_all' );
			$done[] = 'LiteSpeed';
		}
		if ( function_exists( 'rocket_clean_domain' ) ) {
			rocket_clean_domain();
			$done[] = 'WP Rocket';
		}
		if ( function_exists( 'w3tc_flush_all' ) ) {
			w3tc_flush_all();
			$done[] = 'W3 Total Cache';
		}
		if ( function_exists( 'wp_cache_clear_cache' ) ) {
			wp_cache_clear_cache();
			$done[] = 'WP Super Cache';
		}
		if ( function_exists( 'sg_cachepress_purge_cache' ) ) {
			sg_cachepress_purge_cache();
			$done[] = 'SiteGround';
		}
		if ( has_action( 'wpfc_clear_all_cache' ) ) {
			do_action( 'wpfc_clear_all_cache' );
			$done[] = 'WP Fastest Cache';
		}
		if ( class_exists( '\Elementor\Plugin' ) && isset( \Elementor\Plugin::$instance->files_manager ) ) {
			\Elementor\Plugin::$instance->files_manager->clear_cache();
			$done[] = 'Elementor CSS';
		}
		if ( function_exists( 'opcache_reset' ) ) {
			@opcache_reset();
		}
		return self::ok( 'Cleared: ' . implode( ', ', $done ) . '.' );
	}

	private static function cleanup_database() {
		global $wpdb;
		$before = (int) $wpdb->get_var( $wpdb->prepare( "SELECT COUNT(*) FROM {$wpdb->options} WHERE option_name LIKE %s", $wpdb->esc_like( '_transient_' ) . '%' ) );
		delete_expired_transients( true );
		$after = (int) $wpdb->get_var( $wpdb->prepare( "SELECT COUNT(*) FROM {$wpdb->options} WHERE option_name LIKE %s", $wpdb->esc_like( '_transient_' ) . '%' ) );
		return self::ok( 'Removed ' . max( 0, $before - $after ) . ' expired temporary records.' );
	}

	private static function quarantine( $p ) {
		$rel = isset( $p['file'] ) ? ltrim( (string) $p['file'], '/' ) : '';
		if ( ! in_array( $rel, self::QUARANTINE, true ) ) {
			return self::fail( 'Refused: ' . $rel . ' is not on the list of files iSigma may move.' );
		}
		$from = ABSPATH . $rel;
		if ( 'wp-content/debug.log' === $rel ) {
			$from = WP_CONTENT_DIR . '/debug.log';
		}
		if ( ! file_exists( $from ) ) {
			return self::ok( 'Already gone: ' . $rel . '.' );
		}
		$qdir = ISigma_Backup::ensure_dir() . '/quarantine';
		wp_mkdir_p( $qdir );
		$to = $qdir . '/' . gmdate( 'YmdHis' ) . '-' . str_replace( '/', '_', $rel ) . '.quarantined'; // never executable or downloadable as-is
		if ( ! @rename( $from, $to ) ) {
			return self::fail( 'Could not move ' . $rel . ' (file permissions).' );
		}
		$rp = ISigma_Backup::create( 'file_quarantine', 'quarantined ' . $rel, array( 'from' => $from, 'to' => $to ) );
		return self::ok( 'Moved ' . $rel . ' to private quarantine.', $rp );
	}

	// ------------------------------------------------------------ malware cleanup
	/** Resolve a path relative to ABSPATH safely: must exist, must stay inside the site. */
	private static function safe_path( $rel ) {
		$rel  = ltrim( str_replace( '\\', '/', (string) $rel ), '/' );
		$full = realpath( ABSPATH . $rel );
		$root = realpath( ABSPATH );
		if ( ! $full || ! $root || 0 !== strpos( $full, $root ) || ! is_file( $full ) ) {
			return null;
		}
		return $full;
	}

	private static function quarantine_flagged( $p ) {
		$rel = isset( $p['path'] ) ? ltrim( (string) $p['path'], '/' ) : '';
		if ( ! in_array( $rel, ISigma_Malware::flagged_paths(), true ) && ! in_array( $rel, self::QUARANTINE, true ) ) {
			return self::fail( 'Refused: only files flagged by the last malware scan can be quarantined. Run a scan first.' );
		}
		if ( in_array( basename( $rel ), array( 'wp-config.php', 'wp-settings.php', 'wp-load.php' ), true ) ) {
			return self::fail( 'Refused: this file is essential; repair it instead of quarantining it.' );
		}
		$from = self::safe_path( $rel );
		if ( ! $from ) {
			return self::ok( 'Already gone: ' . $rel . '.' );
		}
		$qdir = ISigma_Backup::ensure_dir() . '/quarantine';
		wp_mkdir_p( $qdir );
		$to = $qdir . '/' . gmdate( 'YmdHis' ) . '-' . str_replace( '/', '_', $rel ) . '.quarantined';
		if ( ! @rename( $from, $to ) ) {
			return self::fail( 'Could not move ' . $rel . ' (file permissions).' );
		}
		$rp = ISigma_Backup::create( 'file_quarantine', 'quarantined ' . $rel, array( 'from' => $from, 'to' => $to ) );
		return self::ok( 'Moved ' . $rel . ' to private quarantine.', $rp );
	}

	private static function repair_core_file( $p ) {
		$rel  = isset( $p['path'] ) ? ltrim( (string) $p['path'], '/' ) : '';
		$sums = ISigma_Malware::core_sums();
		if ( ! isset( $sums[ $rel ] ) ) {
			return self::fail( 'Refused: ' . $rel . ' is not a WordPress core file.' );
		}
		$ver = get_bloginfo( 'version' );
		$r   = wp_remote_get( 'https://core.svn.wordpress.org/tags/' . rawurlencode( $ver ) . '/' . implode( '/', array_map( 'rawurlencode', explode( '/', $rel ) ) ), array( 'timeout' => 30 ) );
		if ( is_wp_error( $r ) || 200 !== wp_remote_retrieve_response_code( $r ) ) {
			return self::fail( 'Could not download the official copy of ' . $rel . '.' );
		}
		$body = wp_remote_retrieve_body( $r );
		if ( md5( $body ) !== $sums[ $rel ] ) {
			return self::fail( 'The downloaded copy did not match the official checksum; nothing was changed.' );
		}
		$path = ABSPATH . $rel;
		$data = array( 'path' => $path, 'backup' => null );
		if ( file_exists( $path ) ) {
			$dir = ISigma_Backup::ensure_dir() . '/files';
			wp_mkdir_p( $dir );
			$data['backup'] = $dir . '/' . gmdate( 'YmdHis' ) . '-' . str_replace( '/', '_', $rel );
			@copy( $path, $data['backup'] );
		}
		$rp = ISigma_Backup::create( 'file_backup', 'core file ' . $rel, $data );
		if ( false === @file_put_contents( $path, $body ) ) {
			return self::fail( 'Could not write ' . $rel . ' (file permissions).' );
		}
		return self::ok( 'Replaced ' . $rel . ' with the official WordPress ' . $ver . ' copy.', $rp );
	}

	private static function reinstall_plugin( $p ) {
		$file = self::plugin_file( $p );
		if ( ! $file || '.' === dirname( $file ) ) {
			return self::fail( 'Plugin not found.' );
		}
		$fs = self::fs_ready();
		if ( true !== $fs ) {
			return $fs;
		}
		$slug    = dirname( $file );
		$version = get_plugins()[ $file ]['Version'];
		$rp      = ISigma_Backup::snapshot_component( 'plugin', $file, "plugin {$slug} {$version} before reinstall" );
		if ( is_wp_error( $rp ) ) {
			return self::fail( $rp->get_error_message() );
		}
		$was_active                 = is_plugin_active( $file );
		ISigma_Changes::$skip       = true;
		ISigma_Changes::$current_rp = $rp;
		require_once ABSPATH . 'wp-admin/includes/class-wp-upgrader.php';
		$skin = new WP_Ajax_Upgrader_Skin();
		$res  = ( new Plugin_Upgrader( $skin ) )->install( 'https://downloads.wordpress.org/plugin/' . rawurlencode( $slug ) . '.' . rawurlencode( $version ) . '.zip', array( 'overwrite_package' => true ) );
		ISigma_Changes::$skip       = false;
		ISigma_Changes::$current_rp = null;
		if ( ! $res || is_wp_error( $res ) || is_wp_error( $skin->result ) ) {
			ISigma_Backup::restore( $rp['id'] );
			return self::fail( 'Reinstall failed and the previous files were restored: ' . self::upgrader_errors( $skin ) );
		}
		wp_clean_plugins_cache( true );
		if ( $was_active && ! is_plugin_active( $file ) ) {
			activate_plugin( $file, '', false, true );
		}
		return self::ok( "Reinstalled {$slug} {$version} from WordPress.org (clean official files).", $rp );
	}

	/** Store a design / accessibility patch (CSS + allowlisted markup fixes). Undo = restore point. */
	private static function ui_patch( $p ) {
		if ( isset( $p['apply_to'] ) && 'native' === $p['apply_to'] ) {
			return ISigma_Native::apply( $p ); // into Elementor data / WordPress Additional CSS
		}
		$patch = ISigma_Patches::clean( $p );
		if ( ! $patch['id'] || ( ! $patch['css'] && ! $patch['a11y'] ) ) {
			return self::fail( 'Empty or invalid patch.' );
		}
		$rp  = ISigma_Backup::snapshot_settings( 'patch ' . $patch['id'] . ' before change', array( 'isigma_patches' ) );
		$all = get_option( 'isigma_patches', array() );
		$all = is_array( $all ) ? $all : array();
		$all[ $patch['id'] ] = $patch;
		update_option( 'isigma_patches', $all );
		return self::ok( 'Applied patch: ' . $patch['label'] . '.', $rp );
	}

	private static function fill_alt() {
		global $wpdb;
		$ids = $wpdb->get_col(
			"SELECT p.ID FROM {$wpdb->posts} p LEFT JOIN {$wpdb->postmeta} m ON m.post_id = p.ID AND m.meta_key = '_wp_attachment_image_alt'
			 WHERE p.post_type = 'attachment' AND p.post_mime_type LIKE 'image/%' AND (m.meta_value IS NULL OR m.meta_value = '') LIMIT 500"
		);
		$done = array();
		foreach ( $ids as $id ) {
			$title = get_the_title( $id );
			$base  = $title ? $title : pathinfo( (string) get_attached_file( $id ), PATHINFO_FILENAME );
			$alt   = trim( preg_replace( '/\s+/', ' ', preg_replace( '/[-_]+|\b(img|image|dsc|screenshot|scaled|\d{3,}x\d{3,}|copy|final|\d+)\b/i', ' ', (string) $base ) ) );
			if ( strlen( $alt ) < 3 ) {
				continue;
			}
			update_post_meta( $id, '_wp_attachment_image_alt', ucfirst( mb_substr( $alt, 0, 120 ) ) );
			$done[] = (int) $id;
		}
		if ( ! $done ) {
			return self::ok( 'No images in the media library were missing a description.' );
		}
		$rp = ISigma_Backup::create( 'alt_text', count( $done ) . ' generated image descriptions', array( 'ids' => $done ) );
		return self::ok( 'Added descriptions to ' . count( $done ) . ' images (from their titles and file names).', $rp );
	}
}
