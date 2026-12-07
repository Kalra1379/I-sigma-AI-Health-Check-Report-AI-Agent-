<?php
/**
 * REST routes under /wp-json/isigma/v1/. Every route requires a valid signature.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_API {

	public static function register() {
		$routes = array(
			'status'         => 'status',
			'inventory'      => 'inventory',
			'changes'        => 'changes',
			'restore-points' => 'restore_points',
			'execute'        => 'execute',
			'rollback'       => 'rollback',
			'report'         => 'report',
			'malware-scan'   => 'malware_scan',
			'integrity'      => 'integrity',
			'preview'        => 'preview',
			'security-stats' => 'security_stats',
			'db-analyze'     => 'db_analyze',
			'integrations'   => 'integrations',
		);
		foreach ( $routes as $route => $cb ) {
			register_rest_route( 'isigma/v1', '/' . $route, array(
				'methods'             => 'POST',
				'callback'            => array( __CLASS__, $cb ),
				'permission_callback' => array( 'ISigma_Auth', 'verify' ),
			) );
		}
	}

	private static function body( WP_REST_Request $r ) {
		$b = json_decode( (string) $r->get_body(), true );
		return is_array( $b ) ? $b : array();
	}

	public static function status( WP_REST_Request $r ) {
		return array(
			'ok'             => true,
			'version'        => ISIGMA_VERSION,
			'wp_version'     => get_bloginfo( 'version' ),
			'php'            => PHP_VERSION,
			'site_url'       => home_url( '/' ),
			'writes_allowed' => '1' === (string) get_option( 'isigma_writes_allowed', '0' ),
			'time'           => time(),
			'native'         => class_exists( 'ISigma_Native' ) ? ISigma_Native::capabilities() : null,
		);
	}

	public static function inventory( WP_REST_Request $r ) {
		$b = self::body( $r );
		return ISigma_Inventory::get( ! empty( $b['refresh'] ) );
	}

	public static function changes( WP_REST_Request $r ) {
		$b = self::body( $r );
		return array( 'changes' => ISigma_Changes::since( isset( $b['since'] ) ? (int) $b['since'] : 0 ) );
	}

	public static function restore_points( WP_REST_Request $r ) {
		$out = array();
		foreach ( ISigma_Backup::all() as $rp ) {
			$out[] = array( 'id' => $rp['id'], 'time' => $rp['time'], 'type' => $rp['type'], 'label' => $rp['label'] );
		}
		return array( 'restore_points' => $out );
	}

	public static function execute( WP_REST_Request $r ) {
		$b      = self::body( $r );
		$result = ISigma_Playbooks::run( isset( $b['playbook'] ) ? (string) $b['playbook'] : '', isset( $b['params'] ) ? $b['params'] : array() );
		self::audit( 'execute', isset( $b['playbook'] ) ? $b['playbook'] : '', $result );
		return $result;
	}

	public static function rollback( WP_REST_Request $r ) {
		if ( '1' !== (string) get_option( 'isigma_writes_allowed', '0' ) ) {
			return array( 'ok' => false, 'message' => 'Fixes are switched off in the plugin settings.' );
		}
		ISigma_Auth::as_admin();
		ISigma_Inventory::load_admin();
		$b      = self::body( $r );
		$result = ISigma_Backup::restore( isset( $b['restore_point'] ) ? (string) $b['restore_point'] : '' );
		self::audit( 'rollback', isset( $b['restore_point'] ) ? $b['restore_point'] : '', $result );
		return $result;
	}

	/** Chunked malware scan. Call with {"reset": true} first, then repeat until "done" is true. Read-only. */
	public static function malware_scan( WP_REST_Request $r ) {
		$b = self::body( $r );
		return ISigma_Malware::run( ! empty( $b['reset'] ) );
	}

	/** Do the installed files of a plugin (or core) match the official release? Used after every update. */
	public static function integrity( WP_REST_Request $r ) {
		$b = self::body( $r );
		return ISigma_Malware::integrity( isset( $b['kind'] ) ? (string) $b['kind'] : 'plugin', isset( $b['slug'] ) ? sanitize_key( $b['slug'] ) : '' );
	}

	/** Create a private 30-minute preview of a setting (visitors are not affected). */
	public static function preview( WP_REST_Request $r ) {
		$b       = self::body( $r );
		if ( ! empty( $b['patch'] ) && is_array( $b['patch'] ) ) {
			$token = strtolower( wp_generate_password( 24, false, false ) );
			set_transient( 'isigma_pv_' . $token, array( '__patch' => ISigma_Patches::clean( $b['patch'] ) ), 30 * MINUTE_IN_SECONDS );
			return array( 'ok' => true, 'token' => $token, 'expires_in' => 1800 );
		}
		$setting = isset( $b['setting'] ) ? sanitize_key( $b['setting'] ) : '';
		if ( ! in_array( $setting, ISigma_Playbooks::TOGGLES, true ) ) {
			return new WP_Error( 'isigma_bad_setting', 'Unknown setting', array( 'status' => 400 ) );
		}
		return array( 'ok' => true, 'token' => ISigma_Hardening::create_preview( $setting, ! isset( $b['value'] ) || ! empty( $b['value'] ) ), 'expires_in' => 1800 );
	}

	/** Read-only database health: tables, clutter counts, autoloaded options, server settings. */
	public static function db_analyze( WP_REST_Request $r ) {
		$b = self::body( $r );
		return ISigma_Database::analyze( isset( $b['keep_revisions'] ) ? (int) $b['keep_revisions'] : 3 );
	}

	/** Security, image and cache plugins on the site, Wordfence's open issues, image stats. Read-only. */
	public static function integrations( WP_REST_Request $r ) {
		ISigma_Auth::as_admin();
		return ISigma_Integrations::report();
	}

	public static function security_stats( WP_REST_Request $r ) {
		return ISigma_Firewall::stats();
	}

	/** Latest health summary from iSigma, shown in the Dashboard widget and admin bar (display only). */
	public static function report( WP_REST_Request $r ) {
		$b    = self::body( $r );
		$cats = array();
		foreach ( (array) ( isset( $b['categories'] ) ? $b['categories'] : array() ) as $c ) {
			$cats[] = array( 'name' => sanitize_text_field( $c['name'] ?? '' ), 'grade' => sanitize_text_field( $c['grade'] ?? '' ), 'score' => (int) ( $c['score'] ?? 0 ) );
		}
		$top = array();
		foreach ( array_slice( (array) ( isset( $b['top'] ) ? $b['top'] : array() ), 0, 5 ) as $t ) {
			$top[] = array( 'title' => sanitize_text_field( $t['title'] ?? '' ), 'priority' => sanitize_text_field( $t['priority'] ?? '' ) );
		}
		update_option( 'isigma_report', array(
			'grade'         => substr( sanitize_text_field( $b['grade'] ?? '' ), 0, 2 ),
			'label'         => sanitize_text_field( $b['label'] ?? '' ),
			'score'         => (int) ( $b['score'] ?? 0 ),
			'scanned_at'    => (int) ( $b['scanned_at'] ?? time() ),
			'categories'    => $cats,
			'top'           => $top,
			'cwv_passed'    => isset( $b['cwv_passed'] ) ? (bool) $b['cwv_passed'] : null,
			'report_url'    => esc_url_raw( $b['report_url'] ?? '' ),
			'dashboard_url' => esc_url_raw( $b['dashboard_url'] ?? '' ),
		), false );
		return array( 'ok' => true );
	}

	/** Local audit trail, visible in Settings → iSigma Connector. */
	private static function audit( $action, $what, $result ) {
		$log = get_option( 'isigma_audit', array() );
		array_unshift( $log, array( 'time' => time(), 'action' => $action, 'what' => sanitize_text_field( (string) $what ),
			'ok' => ! empty( $result['ok'] ), 'message' => isset( $result['message'] ) ? wp_strip_all_tags( $result['message'] ) : '' ) );
		update_option( 'isigma_audit', array_slice( $log, 0, 100 ), false );
	}
}
