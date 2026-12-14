<?php
/**
 * Restore points: file backups of plugins/themes, settings snapshots, quarantined files.
 * Stored in a private folder under wp-content with a random name and deny rules.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Backup {

	const KEEP = 40;

	public static function dir() {
		$name = get_option( 'isigma_backup_dir' );
		if ( ! $name ) {
			$name = 'isigma-backups-' . strtolower( wp_generate_password( 12, false, false ) );
			update_option( 'isigma_backup_dir', $name, false );
		}
		return trailingslashit( WP_CONTENT_DIR ) . $name;
	}

	public static function ensure_dir() {
		$d = self::dir();
		if ( ! is_dir( $d ) ) {
			wp_mkdir_p( $d );
		}
		if ( ! file_exists( $d . '/.htaccess' ) ) {
			@file_put_contents( $d . '/.htaccess', "Require all denied\nDeny from all\n" );
			@file_put_contents( $d . '/index.php', "<?php // Silence.\n" );
			@file_put_contents( $d . '/web.config', '<configuration><system.webServer><authorization><deny users="*" /></authorization></system.webServer></configuration>' );
		}
		return $d;
	}

	public static function copy_dir( $src, $dst ) {
		if ( ! is_dir( $src ) ) {
			return false;
		}
		wp_mkdir_p( $dst );
		$it = new RecursiveIteratorIterator(
			new RecursiveDirectoryIterator( $src, RecursiveDirectoryIterator::SKIP_DOTS ),
			RecursiveIteratorIterator::SELF_FIRST
		);
		foreach ( $it as $item ) {
			$target = $dst . DIRECTORY_SEPARATOR . $it->getSubPathName();
			if ( $item->isDir() ) {
				wp_mkdir_p( $target );
			} elseif ( ! @copy( $item->getPathname(), $target ) ) {
				return false;
			}
		}
		return true;
	}

	public static function remove_dir( $dir ) {
		if ( ! is_dir( $dir ) ) {
			return true;
		}
		$it = new RecursiveIteratorIterator(
			new RecursiveDirectoryIterator( $dir, RecursiveDirectoryIterator::SKIP_DOTS ),
			RecursiveIteratorIterator::CHILD_FIRST
		);
		foreach ( $it as $item ) {
			$item->isDir() ? @rmdir( $item->getPathname() ) : @unlink( $item->getPathname() );
		}
		return @rmdir( $dir );
	}

	public static function all() {
		$rps = get_option( 'isigma_restore_points', array() );
		return is_array( $rps ) ? $rps : array();
	}

	public static function get( $id ) {
		foreach ( self::all() as $rp ) {
			if ( $rp['id'] === $id ) {
				return $rp;
			}
		}
		return null;
	}

	/** Create a restore point. $data holds whatever rollback needs for this $type. */
	public static function create( $type, $label, $data ) {
		$id   = 'rp-' . gmdate( 'Ymd-His' ) . '-' . strtolower( wp_generate_password( 4, false, false ) );
		$rp   = array( 'id' => $id, 'time' => time(), 'type' => $type, 'label' => $label, 'data' => $data );
		$rps  = self::all();
		array_unshift( $rps, $rp );
		while ( count( $rps ) > self::KEEP ) {
			$old = array_pop( $rps );
			if ( ! empty( $old['data']['backup'] ) ) {
				self::remove_dir( $old['data']['backup'] );
			}
			if ( ! empty( $old['data']['file'] ) && 0 === strpos( (string) $old['data']['file'], self::dir() ) ) {
				@unlink( $old['data']['file'] );
			}
		}
		update_option( 'isigma_restore_points', $rps, false );
		return $rp;
	}

	public static function update( $id, $fields ) {
		$rps = self::all();
		foreach ( $rps as &$rp ) {
			if ( $rp['id'] === $id ) {
				$rp = array_merge( $rp, $fields );
			}
		}
		update_option( 'isigma_restore_points', $rps, false );
	}

	/** Back up a plugin or theme folder and return a restore point. */
	public static function snapshot_component( $kind, $id_or_file, $label ) {
		self::ensure_dir();
		if ( 'plugin' === $kind ) {
			$folder = dirname( $id_or_file );
			$src    = '.' === $folder ? WP_PLUGIN_DIR . '/' . $id_or_file : WP_PLUGIN_DIR . '/' . $folder;
			if ( ! function_exists( 'get_plugins' ) ) {
				require_once ABSPATH . 'wp-admin/includes/plugin.php';
			}
			$all     = get_plugins();
			$version = isset( $all[ $id_or_file ] ) ? $all[ $id_or_file ]['Version'] : '';
			$active  = is_plugin_active( $id_or_file );
		} else {
			$src     = get_theme_root( $id_or_file ) . '/' . $id_or_file;
			$t       = wp_get_theme( $id_or_file );
			$version = $t->exists() ? $t->get( 'Version' ) : '';
			$active  = get_stylesheet() === $id_or_file;
		}
		$dst = self::dir() . '/' . $kind . '-' . sanitize_file_name( basename( $src ) ) . '-' . gmdate( 'YmdHis' ) . '-' . wp_rand( 100, 999 );
		if ( is_dir( $src ) ) {
			if ( ! self::copy_dir( $src, $dst ) ) {
				return new WP_Error( 'isigma_backup_failed', 'Could not back up ' . basename( $src ) . ' (disk full or no write permission).' );
			}
		} elseif ( is_file( $src ) ) {
			wp_mkdir_p( $dst );
			@copy( $src, $dst . '/' . basename( $src ) );
		}
		return self::create(
			$kind . '_files',
			$label,
			array( 'target' => $id_or_file, 'src' => $src, 'backup' => $dst, 'version' => $version, 'was_active' => $active, 'single_file' => is_file( $src ) )
		);
	}

	/** Snapshot of options (and optionally .htaccess) before a settings change. */
	public static function snapshot_settings( $label, $option_names, $with_htaccess = false ) {
		$opts = array();
		foreach ( $option_names as $n ) {
			$opts[ $n ] = get_option( $n, null );
		}
		$data = array( 'options' => $opts );
		if ( $with_htaccess ) {
			$ht                = ABSPATH . '.htaccess';
			$data['htaccess']  = file_exists( $ht ) ? file_get_contents( $ht ) : null;
		}
		return self::create( 'settings', $label, $data );
	}

	public static function restore( $id ) {
		$rp = self::get( $id );
		if ( ! $rp ) {
			return array( 'ok' => false, 'message' => 'Restore point not found: ' . $id );
		}
		$d = $rp['data'];
		if ( 0 === strpos( (string) $rp['type'], 'db_' ) ) {
			return ISigma_Database::restore( $rp );
		}
		switch ( $rp['type'] ) {
			case 'plugin_files':
			case 'theme_files':
				if ( empty( $d['backup'] ) || ! is_dir( $d['backup'] ) ) {
					return array( 'ok' => false, 'message' => 'Backup files are missing.' );
				}
				if ( ! empty( $d['single_file'] ) ) {
					@copy( $d['backup'] . '/' . basename( $d['src'] ), $d['src'] );
				} else {
					self::remove_dir( $d['src'] );
					if ( ! self::copy_dir( $d['backup'], $d['src'] ) ) {
						return array( 'ok' => false, 'message' => 'Could not copy the backup back.' );
					}
				}
				if ( 'plugin_files' === $rp['type'] && ! empty( $d['was_active'] ) ) {
					if ( ! function_exists( 'activate_plugin' ) ) {
						require_once ABSPATH . 'wp-admin/includes/plugin.php';
					}
					if ( ! is_plugin_active( $d['target'] ) ) {
						activate_plugin( $d['target'], '', false, true );
					}
				}
				if ( 'theme_files' === $rp['type'] && ! empty( $d['was_active'] ) && get_stylesheet() !== $d['target'] ) {
					switch_theme( $d['target'] );
				}
				if ( function_exists( 'wp_clean_plugins_cache' ) ) {
					wp_clean_plugins_cache( true );
				}
				return array( 'ok' => true, 'message' => 'Restored ' . $rp['label'] . ' (version ' . $d['version'] . ').' );

			case 'settings':
				foreach ( (array) $d['options'] as $n => $v ) {
					null === $v ? delete_option( $n ) : update_option( $n, $v );
				}
				if ( array_key_exists( 'htaccess', $d ) && null !== $d['htaccess'] ) {
					@file_put_contents( ABSPATH . '.htaccess', $d['htaccess'] );
				}
				ISigma_Hardening::sync_files(); // uploads rule and firewall loader follow the restored toggles
				return array( 'ok' => true, 'message' => 'Settings restored: ' . $rp['label'] );

			case 'file_quarantine':
				if ( file_exists( $d['to'] ) && @rename( $d['to'], $d['from'] ) ) {
					return array( 'ok' => true, 'message' => 'File moved back: ' . basename( $d['from'] ) );
				}
				return array( 'ok' => false, 'message' => 'Quarantined file not found.' );

			case 'file_backup':
				if ( ! empty( $d['backup'] ) && file_exists( $d['backup'] ) && @copy( $d['backup'], $d['path'] ) ) {
					return array( 'ok' => true, 'message' => 'File restored: ' . basename( $d['path'] ) );
				}
				return array( 'ok' => false, 'message' => 'The backup copy of this file is missing.' );

			case 'alt_text':
				foreach ( (array) $d['ids'] as $aid ) {
					delete_post_meta( (int) $aid, '_wp_attachment_image_alt' );
				}
				return array( 'ok' => true, 'message' => 'Removed ' . count( (array) $d['ids'] ) . ' generated image descriptions.' );

			case 'native_patch':
				return ISigma_Native::restore( $rp );

			case 'image_files':
				return ISigma_Integrations::restore_images( $rp );

			case 'core':
				return array( 'ok' => false, 'message' => 'WordPress core updates cannot be rolled back from here. Restore the host backup taken before ' . $rp['label'] . '.' );
		}
		return array( 'ok' => false, 'message' => 'Unknown restore point type.' );
	}
}
