<?php
/**
 * Design and accessibility patches written by the iSigma agent.
 *
 * A patch is stored in the isigma_patches option (one entry per problem, so each can be undone on its own):
 *   css   scoped CSS printed after the theme's styles
 *   a11y  allowlisted markup fixes applied to the page HTML as it is sent:
 *         frame_titles, link_names, button_names, input_labels, html_lang, allow_zoom
 * Theme and page-builder files are never edited. A patch can be previewed through the private
 * ?isigma_preview=<token> link before it is applied (see ISigma_Hardening::preview()).
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Patches {

	const RULES = array( 'frame_titles', 'link_names', 'button_names', 'input_labels', 'html_lang', 'allow_zoom' );

	public static function clean( $p ) {
		$css = isset( $p['css'] ) ? (string) $p['css'] : '';
		$css = str_ireplace( array( '</', '<', '@import', 'expression(', 'javascript:' ), '', $css );
		$css = preg_replace( '/url\s*\(/i', '', $css );
		return array(
			'id'    => preg_replace( '/[^a-z0-9_]/', '', strtolower( isset( $p['id'] ) ? (string) $p['id'] : '' ) ),
			'label' => sanitize_text_field( isset( $p['label'] ) ? $p['label'] : '' ),
			'css'   => substr( $css, 0, 20000 ),
			'a11y'  => array_values( array_intersect( (array) ( isset( $p['a11y'] ) ? $p['a11y'] : array() ), self::RULES ) ),
		);
	}

	/** Saved patches plus the one being previewed (only for requests with a valid preview token). */
	public static function active() {
		$all = get_option( 'isigma_patches', array() );
		$all = is_array( $all ) ? $all : array();
		$pv  = ISigma_Hardening::preview();
		if ( ! empty( $pv['__patch'] ) && is_array( $pv['__patch'] ) ) {
			$p              = self::clean( $pv['__patch'] );
			$all[ $p['id'] ] = $p;
		}
		return $all;
	}

	public static function init() {
		$all = self::active();
		if ( ! $all || is_admin() ) {
			return;
		}
		$css   = '';
		$rules = array();
		foreach ( $all as $p ) {
			$css  .= $p['css'] ? "/* " . $p['id'] . " */\n" . $p['css'] . "\n" : '';
			$rules = array_merge( $rules, (array) $p['a11y'] );
		}
		if ( $css ) {
			add_action( 'wp_head', function () use ( $css ) {
				echo "<style id=\"isigma-patches\">\n" . $css . "</style>\n"; // already sanitised in clean()
			}, 999 );
		}
		$rules = array_unique( $rules );
		if ( $rules ) {
			add_action( 'template_redirect', function () use ( $rules ) {
				if ( is_feed() || wp_doing_ajax() || ( defined( 'REST_REQUEST' ) && REST_REQUEST ) ) {
					return;
				}
				ob_start( function ( $html ) use ( $rules ) {
					return ISigma_Patches::fix_html( $html, $rules );
				} );
			}, 2 );
		}
	}

	private static function host_label( $href ) {
		$h = strtolower( (string) wp_parse_url( $href, PHP_URL_HOST ) );
		$map = array( 'facebook' => 'Facebook', 'instagram' => 'Instagram', 'linkedin' => 'LinkedIn', 'twitter' => 'X (Twitter)',
			'x.com' => 'X (Twitter)', 'youtube' => 'YouTube', 'tiktok' => 'TikTok', 'pinterest' => 'Pinterest',
			'wa.me' => 'WhatsApp', 'whatsapp' => 'WhatsApp', 'google' => 'Google', 'maps' => 'Map', 'yelp' => 'Yelp' );
		foreach ( $map as $k => $v ) {
			if ( false !== strpos( $h, $k ) ) {
				return $v;
			}
		}
		$home = strtolower( (string) wp_parse_url( home_url(), PHP_URL_HOST ) );
		if ( $h === $home || '' === $h ) {
			return get_bloginfo( 'name' ) . ' home';
		}
		return $h;
	}

	public static function fix_html( $html, $rules ) {
		if ( ! is_string( $html ) || false === stripos( $html, '<html' ) ) {
			return $html;
		}
		if ( in_array( 'html_lang', $rules, true ) ) {
			$html = preg_replace( '/<html\b(?![^>]*\blang=)/i', '<html lang="' . esc_attr( get_bloginfo( 'language' ) ) . '"', $html, 1 );
		}
		if ( in_array( 'allow_zoom', $rules, true ) ) {
			$html = preg_replace_callback( '/<meta[^>]+name=["\']viewport["\'][^>]*>/i', function ( $m ) {
				return preg_replace( '/,?\s*(user-scalable\s*=\s*(no|0)|maximum-scale\s*=\s*1(\.0)?)/i', '', $m[0] );
			}, $html );
		}
		if ( in_array( 'frame_titles', $rules, true ) ) {
			$html = preg_replace_callback( '/<iframe\b(?![^>]*\btitle=)([^>]*)>/i', function ( $m ) {
				$src   = preg_match( '/\bsrc=["\']([^"\']+)/i', $m[1], $s ) ? $s[1] : '';
				$title = preg_match( '/maps|google\.com\/maps/i', $src ) ? 'Map' : ( preg_match( '/youtube|vimeo/i', $src ) ? 'Video' : 'Embedded content' );
				return '<iframe title="' . esc_attr( $title ) . '"' . $m[1] . '>';
			}, $html );
		}
		if ( in_array( 'link_names', $rules, true ) ) {
			$html = preg_replace_callback( '/<a\b([^>]*)>(.*?)<\/a>/is', function ( $m ) {
				if ( preg_match( '/\baria-label(ledby)?=|\btitle=/i', $m[1] ) || '' !== trim( wp_strip_all_tags( $m[2] ) )
					|| preg_match( '/<img[^>]+alt=["\'][^"\']+["\']/i', $m[2] ) || ! preg_match( '/\bhref=["\']([^"\']*)/i', $m[1], $h ) ) {
					return $m[0];
				}
				$href = html_entity_decode( $h[1] );
				if ( '' === $href || '#' === $href[0] ) {
					return $m[0];
				}
				if ( 0 === stripos( $href, 'tel:' ) ) {
					$label = 'Call ' . substr( $href, 4 );
				} elseif ( 0 === stripos( $href, 'mailto:' ) ) {
					$label = 'Email ' . substr( $href, 7 );
				} else {
					$label = self::host_label( $href );
				}
				return '<a aria-label="' . esc_attr( $label ) . '"' . $m[1] . '>' . $m[2] . '</a>';
			}, $html );
		}
		if ( in_array( 'button_names', $rules, true ) ) {
			$html = preg_replace_callback( '/<button\b([^>]*)>(.*?)<\/button>/is', function ( $m ) {
				if ( preg_match( '/\baria-label(ledby)?=|\btitle=/i', $m[1] ) || '' !== trim( wp_strip_all_tags( $m[2] ) ) ) {
					return $m[0];
				}
				$cls   = preg_match( '/\bclass=["\']([^"\']*)/i', $m[1], $c ) ? strtolower( $c[1] ) : '';
				$label = preg_match( '/menu|hamburger|nav/', $cls ) ? 'Menu' : ( preg_match( '/search/', $cls ) ? 'Search' : ( preg_match( '/close/', $cls ) ? 'Close' : 'Button' ) );
				return '<button aria-label="' . $label . '"' . $m[1] . '>' . $m[2] . '</button>';
			}, $html );
		}
		if ( in_array( 'input_labels', $rules, true ) ) {
			preg_match_all( '/<label[^>]+for=["\']([^"\']+)/i', $html, $lf );
			$labelled = array_flip( $lf[1] );
			$html     = preg_replace_callback( '/<(input|select|textarea)\b([^>]*)>/i', function ( $m ) use ( $labelled ) {
				$a = $m[2];
				if ( preg_match( '/\btype=["\']?(hidden|submit|button|image|reset)/i', $a ) || preg_match( '/\baria-label(ledby)?=/i', $a ) ) {
					return $m[0];
				}
				if ( preg_match( '/\bid=["\']([^"\']+)/i', $a, $id ) && isset( $labelled[ $id[1] ] ) ) {
					return $m[0];
				}
				$label = '';
				foreach ( array( 'placeholder', 'value', 'name' ) as $attr ) {
					if ( preg_match( '/\b' . $attr . '=["\']([^"\']+)/i', $a, $v ) ) {
						$label = trim( preg_replace( '/[-_\[\]]+/', ' ', $v[1] ) );
						break;
					}
				}
				return $label ? '<' . $m[1] . ' aria-label="' . esc_attr( ucfirst( $label ) ) . '"' . $a . '>' : $m[0];
			}, $html );
		}
		return $html;
	}
}
