<?php
/**
 * Request signing. The iSigma platform signs every call with HMAC-SHA256 over
 * "timestamp \n nonce \n route \n sha256(body)" using this site's key.
 * Requests older than 5 minutes, replayed nonces and bad signatures are rejected.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Auth {

	const WINDOW = 300;

	public static function activate() {
		if ( ! get_option( 'isigma_key' ) ) {
			self::regenerate();
		}
		add_option( 'isigma_writes_allowed', '0' );
		add_option( 'isigma_toggles', array() );
		add_option( 'isigma_restore_points', array(), '', false );
		add_option( 'isigma_changes', array(), '', false );
		ISigma_Backup::ensure_dir();
	}

	public static function regenerate() {
		update_option( 'isigma_key', bin2hex( random_bytes( 32 ) ), false );
	}

	public static function key() {
		return (string) get_option( 'isigma_key', '' );
	}

	/** REST permission callback. */
	public static function verify( WP_REST_Request $req ) {
		$key   = self::key();
		$ts    = (string) $req->get_header( 'x-isigma-timestamp' );
		$nonce = (string) $req->get_header( 'x-isigma-nonce' );
		$sig   = (string) $req->get_header( 'x-isigma-signature' );

		if ( '' === $key ) {
			return new WP_Error( 'isigma_no_key', 'The iSigma Connector has no site key yet. Open Settings → iSigma Connector.', array( 'status' => 401 ) );
		}
		if ( '' === $ts || '' === $nonce || '' === $sig ) {
			return new WP_Error( 'isigma_unsigned', 'Unsigned request.', array( 'status' => 401 ) );
		}
		if ( abs( time() - (int) $ts ) > self::WINDOW ) {
			return new WP_Error( 'isigma_expired', 'Request expired. Check that the server clock is correct.', array( 'status' => 401 ) );
		}
		if ( ! preg_match( '/^[a-f0-9]{16,64}$/', $nonce ) ) {
			return new WP_Error( 'isigma_bad_nonce', 'Invalid nonce.', array( 'status' => 401 ) );
		}
		$route    = preg_replace( '#^/isigma/v1/#', '', (string) $req->get_route() );
		$expected = hash_hmac( 'sha256', $ts . "\n" . $nonce . "\n" . $route . "\n" . hash( 'sha256', (string) $req->get_body() ), $key );
		if ( ! hash_equals( $expected, $sig ) ) {
			return new WP_Error( 'isigma_bad_signature', 'Invalid signature. The Site Key in iSigma does not match this site.', array( 'status' => 401 ) );
		}
		$nk = 'isigma_n_' . $nonce;
		if ( get_transient( $nk ) ) {
			return new WP_Error( 'isigma_replay', 'Replayed request.', array( 'status' => 401 ) );
		}
		set_transient( $nk, 1, self::WINDOW * 2 );
		update_option( 'isigma_last_seen', time(), false );
		return true;
	}

	/** Run privileged WordPress functions as the first administrator (needed by some upgrader hooks). */
	public static function as_admin() {
		if ( get_current_user_id() ) {
			return;
		}
		$admins = get_users( array( 'role' => 'administrator', 'orderby' => 'ID', 'order' => 'ASC', 'number' => 1, 'fields' => 'ID' ) );
		if ( $admins ) {
			wp_set_current_user( (int) $admins[0] );
		}
	}
}
