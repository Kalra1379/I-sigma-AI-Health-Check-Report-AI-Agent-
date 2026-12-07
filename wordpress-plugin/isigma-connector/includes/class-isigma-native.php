<?php
/**
 * Native fixes: design and accessibility changes written into WordPress itself, where a developer
 * would make them, instead of an iSigma-only style block.
 *
 *   Elementor        the element's own setting in the page's Elementor data (_elementor_data), for that
 *                    one element only. If the element used a global colour, only this element is
 *                    detached from it: the global colour, and every other element using it, stay as they are.
 *   Additional CSS   WordPress's own custom CSS (Appearance → Customize → Additional CSS), in a block
 *                    marked with the fix id. Visible and editable in wp-admin, survives theme and plugin
 *                    updates, and Undo removes exactly that block (anything you added later is kept).
 *   Markup fixes     iframe titles, link and button names… stay as filters (ISigma_Patches): that markup
 *                    comes from theme templates (PHP), which are never edited.
 *
 * Every change has a restore point of type 'native_patch' with what is needed to reverse it.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Native {

	/** Elementor settings the agent may change, per widget. */
	const EL_KEYS = array(
		'heading'     => array( 'title_color' ),
		'button'      => array( 'button_text_color' ),
		'text-editor' => array( 'text_color' ),
	);

	/** Where fixes can land on this site (shown in iSigma). */
	public static function capabilities() {
		$el = class_exists( '\Elementor\Plugin' );
		return array(
			'elementor'      => $el,
			'elementor_ver'  => defined( 'ELEMENTOR_VERSION' ) ? ELEMENTOR_VERSION : null,
			'elementor_pro'  => defined( 'ELEMENTOR_PRO_VERSION' ),
			'additional_css' => function_exists( 'wp_update_custom_css_post' ),
			'theme'          => get_stylesheet(),
			'child_theme'    => get_stylesheet() !== get_template(),
			'block_theme'    => function_exists( 'wp_is_block_theme' ) && wp_is_block_theme(),
		);
	}

	private static function color( $c ) {
		$c = strtolower( trim( (string) $c ) );
		return preg_match( '/^#[0-9a-f]{6}$/', $c ) ? $c : '';
	}

	private static function clean_css( $css ) {
		$css = str_ireplace( array( '</', '<', '@import', 'expression(', 'javascript:' ), '', (string) $css );
		$css = preg_replace( '/url\s*\(/i', '', $css );
		$css = str_replace( array( '/* iSigma fix', 'iSigma fix end' ), '', $css ); // the block markers are ours alone
		return substr( $css, 0, 20000 );
	}

	// ------------------------------------------------------------ apply
	public static function apply( $p ) {
		$id = preg_replace( '/[^a-z0-9_]/', '', strtolower( isset( $p['id'] ) ? (string) $p['id'] : '' ) );
		if ( ! $id ) {
			return array( 'ok' => false, 'message' => 'Invalid patch.' );
		}
		$label = sanitize_text_field( isset( $p['label'] ) ? $p['label'] : $id );
		$done  = array();
		$data  = array( 'patch_id' => $id, 'elementor' => array(), 'css_block' => false, 'patches_before' => get_option( 'isigma_patches', null ) );

		// 1. Elementor element settings
		$css_fallback = '';
		if ( ! empty( $p['elementor'] ) && is_array( $p['elementor'] ) ) {
			$res = self::elementor_colors( array_slice( $p['elementor'], 0, 25 ) );
			$data['elementor'] = $res['originals'];
			if ( $res['changed'] ) {
				$done[] = 'Elementor: ' . $res['changed'] . ' element setting' . ( 1 === $res['changed'] ? '' : 's' ) . ' changed';
			}
			$css_fallback = $res['fallback_css'];
		}

		// 2. Additional CSS (WordPress's own custom CSS)
		$css = array_key_exists( 'css_rest', $p ) ? (string) $p['css_rest'] : ( isset( $p['css'] ) ? (string) $p['css'] : '' );
		$css = trim( self::clean_css( $css . ( $css_fallback ? "\n" . $css_fallback : '' ) ) );
		if ( $css ) {
			if ( ! function_exists( 'wp_update_custom_css_post' ) ) {
				self::restore( array( 'data' => $data ) );
				return array( 'ok' => false, 'message' => 'This WordPress has no Additional CSS (too old). Update WordPress, or use Connector overlay mode.' );
			}
			$current = (string) wp_get_custom_css();
			$block   = "/* iSigma fix: {$id} · {$label} · " . gmdate( 'Y-m-d' ) . " */\n" . $css . "\n/* iSigma fix end: {$id} */";
			$new     = trim( self::remove_block( $current, $id ) . "\n\n" . $block );
			$r       = wp_update_custom_css_post( $new );
			if ( is_wp_error( $r ) ) {
				self::restore( array( 'data' => $data ) );
				return array( 'ok' => false, 'message' => 'Could not save Additional CSS: ' . $r->get_error_message() );
			}
			$data['css_block'] = true;
			$done[]            = 'WordPress Additional CSS: block “iSigma fix: ' . $id . '”';
		}

		// 3. Markup fixes stay as filters (theme templates are never edited)
		$all = get_option( 'isigma_patches', array() );
		$all = is_array( $all ) ? $all : array();
		unset( $all[ $id ] ); // a previous overlay version of the same fix is replaced by the native one
		$a11y = array_values( array_intersect( (array) ( isset( $p['a11y'] ) ? $p['a11y'] : array() ), ISigma_Patches::RULES ) );
		if ( $a11y ) {
			$all[ $id ] = array( 'id' => $id, 'label' => $label, 'css' => '', 'a11y' => $a11y );
			$done[]     = 'markup fixes: ' . implode( ', ', str_replace( '_', ' ', $a11y ) );
		}
		update_option( 'isigma_patches', $all );

		if ( ! $done ) {
			return array( 'ok' => false, 'message' => 'Nothing to change: the elements were not found on the site.' );
		}
		$rp = ISigma_Backup::create( 'native_patch', $label, $data );
		return array( 'ok' => true, 'restore_point' => $rp['id'], 'message' => $label . ' — written into WordPress: ' . implode( '; ', $done ) . '.', 'where' => $done );
	}

	private static function remove_block( $css, $id ) {
		$re = '#\s*/\* iSigma fix: ' . preg_quote( $id, '#' ) . ' .*?/\* iSigma fix end: ' . preg_quote( $id, '#' ) . ' \*/#s';
		return trim( (string) preg_replace( $re, '', (string) $css ) );
	}

	/** Change one setting on specific Elementor elements. Returns originals for the restore point. */
	private static function elementor_colors( $items ) {
		global $wpdb;
		$out = array( 'changed' => 0, 'originals' => array(), 'fallback_css' => '' );
		$by_post = array();
		foreach ( $items as $it ) {
			$eid   = preg_replace( '/[^0-9a-f]/', '', strtolower( (string) ( $it['id'] ?? '' ) ) );
			$wt    = sanitize_key( $it['widget'] ?? '' );
			$key   = sanitize_key( $it['key'] ?? '' );
			$color = self::color( $it['color'] ?? '' );
			$fb    = self::clean_css( $it['css'] ?? '' );
			if ( ! class_exists( '\Elementor\Plugin' ) || strlen( $eid ) < 5 || ! $color || ! in_array( $key, self::EL_KEYS[ $wt ] ?? array(), true ) ) {
				$out['fallback_css'] .= $fb ? $fb . "\n" : '';
				continue;
			}
			$posts = $wpdb->get_col( $wpdb->prepare(
				"SELECT post_id FROM {$wpdb->postmeta} WHERE meta_key = '_elementor_data' AND meta_value LIKE %s LIMIT 3",
				'%' . $wpdb->esc_like( '"id":"' . $eid . '"' ) . '%'
			) );
			if ( ! $posts ) {
				$out['fallback_css'] .= $fb ? $fb . "\n" : '';
				continue;
			}
			foreach ( $posts as $pid ) {
				$by_post[ (int) $pid ][] = array( 'eid' => $eid, 'key' => $key, 'color' => $color, 'fb' => $fb );
			}
		}
		foreach ( $by_post as $pid => $changes ) {
			$raw  = get_post_meta( $pid, '_elementor_data', true );
			$tree = is_array( $raw ) ? $raw : json_decode( (string) $raw, true );
			if ( ! is_array( $tree ) ) {
				continue;
			}
			$hit = 0;
			foreach ( $changes as $c ) {
				if ( self::set_in_tree( $tree, $c['eid'], $c['key'], $c['color'] ) ) {
					$hit++;
				} else {
					$out['fallback_css'] .= $c['fb'] ? $c['fb'] . "\n" : '';
				}
			}
			if ( ! $hit ) {
				continue;
			}
			$out['originals'][] = array( 'post_id' => $pid, 'meta' => is_array( $raw ) ? wp_json_encode( $raw ) : (string) $raw );
			update_post_meta( $pid, '_elementor_data', wp_slash( wp_json_encode( $tree ) ) );
			delete_post_meta( $pid, '_elementor_css' ); // Elementor rebuilds this page's CSS file from the new data
			$out['changed'] += $hit;
		}
		if ( $out['changed'] ) {
			self::elementor_flush();
		}
		return $out;
	}

	private static function set_in_tree( &$nodes, $eid, $key, $color ) {
		foreach ( $nodes as &$n ) {
			if ( ! is_array( $n ) ) {
				continue;
			}
			if ( isset( $n['id'] ) && $n['id'] === $eid ) {
				if ( ! isset( $n['settings'] ) || ! is_array( $n['settings'] ) ) {
					$n['settings'] = array();
				}
				$n['settings'][ $key ] = $color;
				if ( isset( $n['settings']['__globals__'][ $key ] ) ) {
					unset( $n['settings']['__globals__'][ $key ] ); // detach THIS element from the global colour only
				}
				return true;
			}
			if ( ! empty( $n['elements'] ) && is_array( $n['elements'] ) && self::set_in_tree( $n['elements'], $eid, $key, $color ) ) {
				return true;
			}
		}
		return false;
	}

	private static function elementor_flush() {
		if ( class_exists( '\Elementor\Plugin' ) && isset( \Elementor\Plugin::$instance->files_manager ) ) {
			\Elementor\Plugin::$instance->files_manager->clear_cache();
		}
	}

	// ------------------------------------------------------------ undo
	public static function restore( $rp ) {
		$d    = isset( $rp['data'] ) ? $rp['data'] : array();
		$done = array();
		foreach ( (array) ( $d['elementor'] ?? array() ) as $o ) {
			update_post_meta( (int) $o['post_id'], '_elementor_data', wp_slash( (string) $o['meta'] ) );
			delete_post_meta( (int) $o['post_id'], '_elementor_css' );
			$done[] = 'Elementor page ' . (int) $o['post_id'];
		}
		if ( ! empty( $d['elementor'] ) ) {
			self::elementor_flush();
		}
		if ( ! empty( $d['css_block'] ) && function_exists( 'wp_update_custom_css_post' ) ) {
			wp_update_custom_css_post( self::remove_block( (string) wp_get_custom_css(), (string) $d['patch_id'] ) );
			$done[] = 'Additional CSS block removed';
		}
		if ( array_key_exists( 'patches_before', $d ) ) {
			null === $d['patches_before'] ? delete_option( 'isigma_patches' ) : update_option( 'isigma_patches', $d['patches_before'] );
		}
		return array( 'ok' => true, 'message' => 'Design fix undone' . ( $done ? ': ' . implode( ', ', $done ) : '' ) . '.' );
	}
}
