<?php
/**
 * Works alongside the security, image and cache plugins the site already uses.
 *
 *   detect()          which known plugins are installed and active (Wordfence, Sucuri, Solid Security,
 *                     All-In-One Security, MalCare, Jetpack Protect; Smush, ShortPixel, EWWW, Imagify,
 *                     Optimole, Converter for Media, LiteSpeed; WP Rocket, W3TC…)
 *   wordfence()       Wordfence's own open scan issues (read-only, from its issues table), so iSigma's
 *                     report and Fix center include what Wordfence found
 *   images()          media-library statistics: oversized originals, WebP support
 *   optimize_images() native image optimization with WordPress's own image editor (GD / Imagick):
 *                     oversized originals are scaled down and recompressed; every original is backed
 *                     up first (restore point 'image_files'), and a result that is not smaller is discarded
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Integrations {

	const KNOWN = array(
		'wordfence/wordfence.php'                               => array( 'security', 'Wordfence' ),
		'sucuri-scanner/sucuri.php'                             => array( 'security', 'Sucuri Security' ),
		'better-wp-security/better-wp-security.php'             => array( 'security', 'Solid Security' ),
		'all-in-one-wp-security-and-firewall/wp-security.php'   => array( 'security', 'All-In-One Security' ),
		'malcare-security/malcare.php'                          => array( 'security', 'MalCare' ),
		'jetpack-protect/jetpack-protect.php'                   => array( 'security', 'Jetpack Protect' ),
		'wp-smushit/wp-smush.php'                               => array( 'images', 'Smush' ),
		'wp-smush-pro/wp-smush.php'                             => array( 'images', 'Smush Pro' ),
		'shortpixel-image-optimiser/wp-shortpixel.php'          => array( 'images', 'ShortPixel' ),
		'ewww-image-optimizer/ewww-image-optimizer.php'         => array( 'images', 'EWWW Image Optimizer' ),
		'imagify/imagify.php'                                   => array( 'images', 'Imagify' ),
		'optimole-wp/optimole-wp.php'                           => array( 'images', 'Optimole' ),
		'webp-converter-for-media/webp-converter-for-media.php' => array( 'images', 'Converter for Media' ),
		'litespeed-cache/litespeed-cache.php'                   => array( 'cache', 'LiteSpeed Cache' ),
		'wp-rocket/wp-rocket.php'                               => array( 'cache', 'WP Rocket' ),
		'w3-total-cache/w3-total-cache.php'                     => array( 'cache', 'W3 Total Cache' ),
		'wp-super-cache/wp-cache.php'                           => array( 'cache', 'WP Super Cache' ),
		'wp-fastest-cache/wpFastestCache.php'                   => array( 'cache', 'WP Fastest Cache' ),
		'hostinger/hostinger.php'                               => array( 'host', 'Hostinger Tools' ),
	);

	const MAX_PX      = 2560;
	const BUDGET_SECS = 25;

	public static function detect() {
		if ( ! function_exists( 'get_plugins' ) ) {
			require_once ABSPATH . 'wp-admin/includes/plugin.php';
		}
		$all = get_plugins();
		$out = array();
		foreach ( self::KNOWN as $file => $info ) {
			if ( isset( $all[ $file ] ) ) {
				$out[] = array( 'file' => $file, 'kind' => $info[0], 'name' => $info[1], 'version' => $all[ $file ]['Version'],
					'active' => is_plugin_active( $file ) );
			}
		}
		return $out;
	}

	/** Wordfence's open issues, read-only. Works with old (wfIssues) and new (wfissues) table names. */
	public static function wordfence() {
		global $wpdb;
		if ( ! class_exists( 'wfConfig' ) && ! defined( 'WORDFENCE_VERSION' ) ) {
			return null;
		}
		$out = array( 'active' => true, 'version' => defined( 'WORDFENCE_VERSION' ) ? WORDFENCE_VERSION : null, 'issues' => array(), 'open' => 0 );
		foreach ( array( $wpdb->base_prefix . 'wfissues', $wpdb->base_prefix . 'wfIssues' ) as $t ) {
			if ( $wpdb->get_var( $wpdb->prepare( 'SHOW TABLES LIKE %s', $t ) ) !== $t ) {
				continue;
			}
			$rows = $wpdb->get_results( "SELECT type, severity, shortMsg, time FROM `{$t}` WHERE status = 'new' ORDER BY severity DESC, time DESC LIMIT 25", ARRAY_A );
			$out['open'] = (int) $wpdb->get_var( "SELECT COUNT(*) FROM `{$t}` WHERE status = 'new'" );
			foreach ( (array) $rows as $r ) {
				$sev = (int) $r['severity'];
				// Wordfence 7.x: 100 critical, 75 high, 50 medium, 25 low. Older: 1 critical, 2 warning.
				$level = ( $sev >= 75 || 1 === $sev ) ? 'critical' : ( $sev >= 50 || 2 === $sev ? 'high' : 'medium' );
				$out['issues'][] = array( 'type' => sanitize_key( $r['type'] ), 'level' => $level,
					'message' => wp_strip_all_tags( (string) $r['shortMsg'] ), 'time' => (int) $r['time'] );
			}
			break;
		}
		if ( class_exists( 'wfConfig' ) && method_exists( 'wfConfig', 'get' ) ) {
			$out['last_scan'] = (int) wfConfig::get( 'scanTime', 0 );
		}
		return $out;
	}

	public static function images() {
		global $wpdb;
		$ids  = $wpdb->get_col( "SELECT ID FROM {$wpdb->posts} WHERE post_type = 'attachment' AND post_mime_type IN ('image/jpeg','image/png') ORDER BY ID DESC LIMIT 3000" );
		$big  = array();
		$total = 0;
		foreach ( $ids as $id ) {
			$file = get_attached_file( (int) $id );
			if ( ! $file || ! file_exists( $file ) ) {
				continue;
			}
			$total++;
			$kb = (int) round( filesize( $file ) / 1024 );
			if ( $kb >= 400 ) {
				$meta  = wp_get_attachment_metadata( (int) $id );
				$big[] = array( 'id' => (int) $id, 'file' => basename( $file ), 'kb' => $kb,
					'w' => (int) ( $meta['width'] ?? 0 ), 'h' => (int) ( $meta['height'] ?? 0 ) );
			}
		}
		usort( $big, function ( $a, $b ) {
			return $b['kb'] - $a['kb'];
		} );
		return array(
			'images'         => $total,
			'oversized'      => count( $big ),
			'oversized_mb'   => round( array_sum( wp_list_pluck( $big, 'kb' ) ) / 1024, 1 ),
			'top'            => array_slice( $big, 0, 15 ),
			'webp_supported' => function_exists( 'wp_image_editor_supports' ) && wp_image_editor_supports( array( 'mime_type' => 'image/webp' ) ),
		);
	}

	public static function report() {
		return array( 'ok' => true, 'plugins' => self::detect(), 'wordfence' => self::wordfence(), 'images' => self::images(),
			'native' => ISigma_Native::capabilities() );
	}

	/** Scale down and recompress oversized originals with WordPress's own image editor. */
	public static function optimize_images( $p ) {
		$limit   = max( 1, min( 40, (int) ( $p['limit'] ?? 20 ) ) );
		$max_px  = max( 1200, min( 4000, (int) ( $p['max_px'] ?? 2048 ) ) );
		$quality = max( 60, min( 92, (int) ( $p['quality'] ?? 82 ) ) );
		$only    = array_map( 'intval', (array) ( $p['ids'] ?? array() ) );
		$list    = $only ? $only : wp_list_pluck( self::images()['top'], 'id' );
		$dir     = ISigma_Backup::ensure_dir() . '/images-' . gmdate( 'YmdHis' ) . '-' . wp_rand( 100, 999 );
		wp_mkdir_p( $dir );
		$t0    = microtime( true );
		$files = array();
		$saved = 0;
		foreach ( array_slice( $list, 0, $limit ) as $id ) {
			if ( microtime( true ) - $t0 > self::BUDGET_SECS ) {
				break;
			}
			$file = get_attached_file( $id );
			$mime = get_post_mime_type( $id );
			if ( ! $file || ! file_exists( $file ) || ! in_array( $mime, array( 'image/jpeg', 'image/png' ), true ) ) {
				continue;
			}
			$before = filesize( $file );
			$backup = $dir . '/' . $id . '-' . basename( $file );
			if ( ! @copy( $file, $backup ) ) {
				return array( 'ok' => false, 'message' => 'Could not back up ' . basename( $file ) . ' (disk full or no write permission). Nothing was changed after this point.' );
			}
			$meta = wp_get_attachment_metadata( $id );
			$ed   = wp_get_image_editor( $file );
			if ( is_wp_error( $ed ) ) {
				@unlink( $backup );
				continue;
			}
			$size = $ed->get_size();
			if ( $size['width'] > $max_px || $size['height'] > $max_px ) {
				$ed->resize( $max_px, $max_px, false );
			}
			if ( 'image/jpeg' === $mime ) {
				$ed->set_quality( $quality );
			}
			$tmp = $file . '.isigma-tmp';
			$res = $ed->save( $tmp, $mime );
			if ( is_wp_error( $res ) || ! file_exists( $res['path'] ) || filesize( $res['path'] ) >= $before * 0.95 ) {
				if ( ! is_wp_error( $res ) && ! empty( $res['path'] ) ) {
					@unlink( $res['path'] );
				}
				@unlink( $backup );
				continue; // not meaningfully smaller: keep the original
			}
			if ( ! @rename( $res['path'], $file ) ) {
				@unlink( $res['path'] );
				@unlink( $backup );
				continue;
			}
			$files[] = array( 'id' => $id, 'path' => $file, 'backup' => $backup, 'w' => (int) ( $meta['width'] ?? 0 ), 'h' => (int) ( $meta['height'] ?? 0 ) );
			if ( is_array( $meta ) && ! empty( $res['width'] ) ) {
				$meta['width']  = (int) $res['width'];
				$meta['height'] = (int) $res['height'];
				wp_update_attachment_metadata( $id, $meta );
			}
			clearstatcache( true, $file );
			$saved += $before - filesize( $file );
		}
		if ( ! $files ) {
			ISigma_Backup::remove_dir( $dir );
			return array( 'ok' => true, 'message' => 'No image could be made meaningfully smaller: nothing was changed.', 'restore_point' => null );
		}
		$rp = ISigma_Backup::create( 'image_files', 'Optimized ' . count( $files ) . ' images', array( 'files' => $files, 'backup' => $dir ) );
		return array( 'ok' => true, 'restore_point' => $rp['id'],
			'message' => 'Optimized ' . count( $files ) . ' images with WordPress\'s image editor (max ' . $max_px . ' px, quality ' . $quality . '): saved ' . round( $saved / 1048576, 1 ) . ' MB. Originals are backed up.' );
	}

	public static function restore_images( $rp ) {
		$n = 0;
		foreach ( (array) ( $rp['data']['files'] ?? array() ) as $f ) {
			if ( file_exists( $f['backup'] ) && @copy( $f['backup'], $f['path'] ) ) {
				$meta = wp_get_attachment_metadata( (int) $f['id'] );
				if ( is_array( $meta ) && $f['w'] ) {
					$meta['width']  = (int) $f['w'];
					$meta['height'] = (int) $f['h'];
					wp_update_attachment_metadata( (int) $f['id'], $meta );
				}
				$n++;
			}
		}
		return array( 'ok' => $n > 0, 'message' => $n ? "Restored {$n} original images." : 'The image backups are missing.' );
	}
}
