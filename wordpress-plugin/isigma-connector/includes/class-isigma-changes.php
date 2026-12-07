<?php
/**
 * Records every plugin/theme/core change, including the host's automatic updates and
 * updates done by a person in wp-admin, and backs up the old version first.
 * That is what lets the agent undo "the host auto-updated the payment plugin at 2:14
 * and checkout broke at 2:16" in minutes.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Changes {

	/** Set while an iSigma playbook runs its own backup, so the hook does not back up twice. */
	public static $skip = false;
	/** Restore point created by the running iSigma playbook (linked into the change log). */
	public static $current_rp = null;
	private static $pending = array();

	public static function init() {
		add_filter( 'upgrader_pre_install', array( __CLASS__, 'before' ), 5, 2 );
		add_action( 'upgrader_process_complete', array( __CLASS__, 'after' ), 20, 2 );
	}

	public static function before( $response, $extra ) {
		if ( self::$skip || is_wp_error( $response ) ) {
			return $response;
		}
		$rp = null;
		if ( ! empty( $extra['plugin'] ) ) {
			$rp = ISigma_Backup::snapshot_component( 'plugin', $extra['plugin'], 'plugin ' . ISigma_Inventory::slug( $extra['plugin'] ) );
			$k  = 'plugin:' . $extra['plugin'];
		} elseif ( ! empty( $extra['theme'] ) ) {
			$rp = ISigma_Backup::snapshot_component( 'theme', $extra['theme'], 'theme ' . $extra['theme'] );
			$k  = 'theme:' . $extra['theme'];
		}
		if ( $rp && ! is_wp_error( $rp ) ) {
			self::$pending[ $k ] = $rp;
		}
		return $response;
	}

	public static function after( $upgrader, $options ) {
		if ( empty( $options['action'] ) || 'update' !== $options['action'] ) {
			return;
		}
		$who = wp_doing_cron() ? 'automatic update' : ( self::$skip ? 'iSigma' : 'a person in wp-admin' );
		if ( 'plugin' === $options['type'] && ! empty( $options['plugins'] ) ) {
			if ( ! function_exists( 'get_plugins' ) ) {
				require_once ABSPATH . 'wp-admin/includes/plugin.php';
			}
			wp_clean_plugins_cache( false );
			$all = get_plugins();
			foreach ( (array) $options['plugins'] as $file ) {
				$rp  = isset( self::$pending[ 'plugin:' . $file ] ) ? self::$pending[ 'plugin:' . $file ] : self::$current_rp;
				$old = $rp ? $rp['data']['version'] : '?';
				$new = isset( $all[ $file ] ) ? $all[ $file ]['Version'] : '?';
				$label = ( isset( $all[ $file ] ) ? $all[ $file ]['Name'] : $file ) . " {$old} → {$new}";
				self::record( 'plugin', $file, $label, $who, $rp );
			}
		} elseif ( 'theme' === $options['type'] && ! empty( $options['themes'] ) ) {
			foreach ( (array) $options['themes'] as $st ) {
				$rp  = isset( self::$pending[ 'theme:' . $st ] ) ? self::$pending[ 'theme:' . $st ] : self::$current_rp;
				$old = $rp ? $rp['data']['version'] : '?';
				$label = "theme {$st} {$old} → " . wp_get_theme( $st )->get( 'Version' );
				self::record( 'theme', $st, $label, $who, $rp );
			}
		} elseif ( 'core' === $options['type'] ) {
			self::record( 'core', 'wordpress', 'WordPress → ' . get_bloginfo( 'version' ), $who, null );
		}
	}

	public static function record( $type, $target, $label, $who, $rp ) {
		if ( $rp ) {
			ISigma_Backup::update( $rp['id'], array( 'label' => $label ) );
		}
		$log = get_option( 'isigma_changes', array() );
		array_unshift( $log, array( 'time' => time(), 'type' => $type, 'target' => $target, 'label' => $label,
			'by' => $who, 'restore_point' => $rp ? $rp['id'] : null ) );
		update_option( 'isigma_changes', array_slice( $log, 0, 100 ), false );
	}

	public static function since( $ts ) {
		return array_values( array_filter( (array) get_option( 'isigma_changes', array() ), function ( $c ) use ( $ts ) {
			return $c['time'] >= $ts;
		} ) );
	}
}
