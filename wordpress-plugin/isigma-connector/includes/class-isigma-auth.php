<?php
/**
 * Request signing (Connector 1.5).
 *
 * The iSigma platform signs every call with HMAC-SHA256 using this site's key, over
 *
 *     "v2" \n METHOD \n route \n canonical query \n timestamp \n nonce \n sha256(body)
 *
 * so neither the HTTP method, the route, the query string nor the body can be changed in transit.
 * The canonical query is every query parameter except rest_route, sorted by name, encoded with
 * rawurlencode and joined with "&" (empty when there are none).
 *
 * Rejected: unsigned requests, timestamps that are not plain digits or older than 5 minutes,
 * replayed nonces, bad signatures, and (when the owner set an allowlist) requests from other IPs.
 * The older v1 signature (without method and query) is no longer accepted.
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

	// ---------------------------------------------------------------- signature
	public static function canonical_query( $params ) {
		$params = (array) $params;
		unset( $params['rest_route'] );
		ksort( $params, SORT_STRING );
		$out = array();
		foreach ( $params as $k => $v ) {
			if ( ! is_scalar( $v ) ) {
				return null; // nested query parameters are never sent by iSigma
			}
			$out[] = rawurlencode( (string) $k ) . '=' . rawurlencode( (string) $v );
		}
		return implode( '&', $out );
	}

	/**
	 * Check timestamp and signature (no nonce bookkeeping, so the firewall can use it too).
	 * Returns true or a WP_Error.
	 */
	public static function check_signature( $method, $route, $query, $body, $ts, $nonce, $sig ) {
		$key = self::key();
		if ( '' === $key ) {
			return new WP_Error( 'isigma_no_key', 'The iSigma Connector has no site key yet. Open Settings → iSigma Connector.', array( 'status' => 401 ) );
		}
		$ts = (string) $ts;
		if ( '' === $ts || '' === (string) $nonce || '' === (string) $sig ) {
			return new WP_Error( 'isigma_unsigned', 'Unsigned request (this Connector needs iSigma 1.5 signatures: restart or update the iSigma server).', array( 'status' => 401 ) );
		}
		if ( ! ctype_digit( $ts ) || strlen( $ts ) > 12 ) {
			return new WP_Error( 'isigma_bad_timestamp', 'Invalid timestamp.', array( 'status' => 401 ) );
		}
		if ( abs( time() - (int) $ts ) > self::WINDOW ) {
			return new WP_Error( 'isigma_expired', 'Request expired. Check that the server clock is correct.', array( 'status' => 401 ) );
		}
		if ( ! preg_match( '/^[a-f0-9]{16,64}$/', (string) $nonce ) ) {
			return new WP_Error( 'isigma_bad_nonce', 'Invalid nonce.', array( 'status' => 401 ) );
		}
		$cq = self::canonical_query( $query );
		if ( null === $cq ) {
			return new WP_Error( 'isigma_bad_query', 'Unexpected query parameters.', array( 'status' => 401 ) );
		}
		$msg      = implode( "\n", array( 'v2', strtoupper( (string) $method ), (string) $route, $cq, $ts, (string) $nonce, hash( 'sha256', (string) $body ) ) );
		$expected = hash_hmac( 'sha256', $msg, $key );
		if ( ! hash_equals( $expected, (string) $sig ) ) {
			return new WP_Error( 'isigma_bad_signature', 'Invalid signature. The Site Key in iSigma does not match this site.', array( 'status' => 401 ) );
		}
		return true;
	}

	// ---------------------------------------------------------------- IP allowlist (optional)
	/** One IP or CIDR range per entry, e.g. 203.0.113.7 or 203.0.113.0/24 or 2001:db8::/32. */
	public static function allowlist() {
		$raw = (string) get_option( 'isigma_ip_allowlist', '' );
		$out = array();
		foreach ( preg_split( '/[\s,]+/', $raw ) as $e ) {
			$e = trim( $e );
			if ( '' !== $e && self::valid_range( $e ) ) {
				$out[] = $e;
			}
		}
		return $out;
	}

	public static function valid_range( $e ) {
		$p = explode( '/', $e, 2 );
		if ( ! filter_var( $p[0], FILTER_VALIDATE_IP ) ) {
			return false;
		}
		if ( isset( $p[1] ) ) {
			$max = false !== strpos( $p[0], ':' ) ? 128 : 32;
			return ctype_digit( $p[1] ) && (int) $p[1] <= $max;
		}
		return true;
	}

	public static function ip_in( $ip, $range ) {
		$p   = explode( '/', $range, 2 );
		$a   = @inet_pton( $ip );
		$b   = @inet_pton( $p[0] );
		if ( false === $a || false === $b || strlen( $a ) !== strlen( $b ) ) {
			return false;
		}
		$bits = isset( $p[1] ) ? (int) $p[1] : strlen( $a ) * 8;
		$full = intdiv( $bits, 8 );
		if ( substr( $a, 0, $full ) !== substr( $b, 0, $full ) ) {
			return false;
		}
		$rest = $bits % 8;
		if ( ! $rest ) {
			return true;
		}
		$mask = chr( ( 0xff << ( 8 - $rest ) ) & 0xff );
		return ( $a[ $full ] & $mask ) === ( $b[ $full ] & $mask );
	}

	public static function ip_allowed( $ip ) {
		$list = self::allowlist();
		if ( ! $list ) {
			return true;
		}
		foreach ( $list as $r ) {
			if ( self::ip_in( $ip, $r ) ) {
				return true;
			}
		}
		return false;
	}

	// ---------------------------------------------------------------- REST permission callback
	public static function verify( WP_REST_Request $req ) {
		$ip = ISigma_Firewall::ip();
		if ( get_option( 'isigma_last_ip' ) !== $ip ) {
			update_option( 'isigma_last_ip', $ip, false );
		}
		if ( ! self::ip_allowed( $ip ) ) {
			return new WP_Error( 'isigma_ip_not_allowed', 'This IP (' . $ip . ') is not on the iSigma allowlist in Settings → iSigma Connector.', array( 'status' => 403 ) );
		}
		$route = preg_replace( '#^/isigma/v1/#', '', (string) $req->get_route() );
		$ok    = self::check_signature( $req->get_method(), $route, $req->get_query_params(), (string) $req->get_body(),
			$req->get_header( 'x-isigma-timestamp' ), $req->get_header( 'x-isigma-nonce' ), $req->get_header( 'x-isigma-signature-v2' ) );
		if ( true !== $ok ) {
			return $ok;
		}
		$nonce = (string) $req->get_header( 'x-isigma-nonce' );
		$nk    = 'isigma_n_' . $nonce;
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
