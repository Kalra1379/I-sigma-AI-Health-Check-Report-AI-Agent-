<?php
/**
 * Settings → iSigma Connector: the Site Key, the "allow fixes" switch, restore points
 * (with a Restore button that works even if the iSigma platform is offline) and the audit log.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Admin {

	public static function init() {
		add_action( 'admin_menu', array( __CLASS__, 'menu' ) );
		add_action( 'admin_post_isigma_save', array( __CLASS__, 'save' ) );
		add_action( 'admin_post_isigma_restore', array( __CLASS__, 'restore' ) );
		add_action( 'wp_dashboard_setup', array( __CLASS__, 'dashboard_widget' ) );
		add_action( 'admin_bar_menu', array( __CLASS__, 'admin_bar' ), 90 );
		add_filter( 'plugin_action_links_' . plugin_basename( ISIGMA_FILE ), function ( $l ) {
			array_unshift( $l, '<a href="' . esc_url( admin_url( 'options-general.php?page=isigma' ) ) . '">Settings</a>' );
			return $l;
		} );
	}

	private static function grade_colors( $g ) {
		$map = array( 'A' => array( '#12704e', '#e3f3ec' ), 'B' => array( '#2f7d32', '#e9f5e3' ), 'C' => array( '#b45309', '#fdf0e1' ),
			'D' => array( '#c2410c', '#fde9dc' ), 'F' => array( '#b42318', '#fde8e6' ) );
		return isset( $map[ $g ] ) ? $map[ $g ] : array( '#6b7280', '#eceef2' );
	}

	/** Dashboard → "Website health · iSigma": grade, category grades and top issues from the last check. */
	public static function dashboard_widget() {
		if ( current_user_can( 'manage_options' ) ) {
			wp_add_dashboard_widget( 'isigma_health', 'Website health · iSigma', array( __CLASS__, 'render_widget' ) );
		}
	}

	public static function render_widget() {
		$r = get_option( 'isigma_report' );
		if ( ! $r || empty( $r['grade'] ) ) {
			echo '<p>No health check received yet. Connect this site in the iSigma dashboard (Settings → iSigma Connector shows the key), then run a health check.</p>';
			return;
		}
		list( $fg, $bg ) = self::grade_colors( $r['grade'] );
		echo '<div style="display:flex;gap:14px;align-items:center;margin-bottom:12px">';
		printf( '<div style="width:64px;height:64px;border-radius:16px;display:grid;place-items:center;font:700 34px/1 sans-serif;color:%s;background:%s">%s</div>', esc_attr( $fg ), esc_attr( $bg ), esc_html( $r['grade'] ) );
		printf( '<div><div style="font-size:20px;font-weight:600">%d / 100 · %s</div><div style="color:#646970">Checked %s ago%s</div></div></div>',
			(int) $r['score'], esc_html( $r['label'] ), esc_html( human_time_diff( (int) $r['scanned_at'] ) ),
			null === $r['cwv_passed'] ? '' : ( $r['cwv_passed'] ? ' · Core Web Vitals passed' : ' · Core Web Vitals not passed' ) );
		echo '<table class="widefat striped" style="margin-bottom:10px"><tbody>';
		foreach ( $r['categories'] as $c ) {
			list( $cf, $cb ) = self::grade_colors( $c['grade'] );
			printf( '<tr><td>%s</td><td style="text-align:right"><span style="display:inline-block;min-width:22px;text-align:center;font-weight:700;border-radius:5px;padding:1px 6px;color:%s;background:%s">%s</span> %d</td></tr>',
				esc_html( $c['name'] ), esc_attr( $cf ), esc_attr( $cb ), esc_html( $c['grade'] ), (int) $c['score'] );
		}
		echo '</tbody></table>';
		if ( $r['top'] ) {
			echo '<p style="margin:8px 0 4px"><strong>Fix first</strong></p><ul style="margin:0 0 10px 18px;list-style:disc">';
			foreach ( $r['top'] as $t ) {
				printf( '<li><strong>%s</strong> %s</li>', esc_html( $t['priority'] ), esc_html( $t['title'] ) );
			}
			echo '</ul>';
		}
		echo '<p>';
		if ( $r['report_url'] ) {
			printf( '<a class="button button-primary" target="_blank" rel="noopener" href="%s">Open full report</a> ', esc_url( $r['report_url'] ) );
		}
		if ( $r['dashboard_url'] ) {
			printf( '<a class="button" target="_blank" rel="noopener" href="%s">iSigma dashboard</a>', esc_url( $r['dashboard_url'] ) );
		}
		echo '</p>';
	}

	/** Small grade badge in the admin bar for administrators. */
	public static function admin_bar( $bar ) {
		$r = get_option( 'isigma_report' );
		if ( ! current_user_can( 'manage_options' ) || ! $r || empty( $r['grade'] ) ) {
			return;
		}
		$bar->add_node( array(
			'id'    => 'isigma-grade',
			'title' => 'Health: ' . esc_html( $r['grade'] ) . ' (' . (int) $r['score'] . ')',
			'href'  => admin_url( 'index.php#isigma_health' ),
		) );
	}

	public static function menu() {
		add_options_page( 'iSigma Connector', 'iSigma Connector', 'manage_options', 'isigma', array( __CLASS__, 'page' ) );
	}

	public static function save() {
		if ( ! current_user_can( 'manage_options' ) ) {
			wp_die( 'Not allowed' );
		}
		check_admin_referer( 'isigma_save' );
		if ( ! empty( $_POST['regenerate'] ) ) {
			ISigma_Auth::regenerate();
		}
		update_option( 'isigma_writes_allowed', empty( $_POST['writes_allowed'] ) ? '0' : '1' );
		wp_safe_redirect( admin_url( 'options-general.php?page=isigma&saved=1' ) );
		exit;
	}

	public static function restore() {
		if ( ! current_user_can( 'manage_options' ) ) {
			wp_die( 'Not allowed' );
		}
		check_admin_referer( 'isigma_restore' );
		ISigma_Inventory::load_admin();
		$r = ISigma_Backup::restore( sanitize_text_field( wp_unslash( $_POST['rp'] ) ) );
		ISigma_Playbooks::clear_cache();
		wp_safe_redirect( admin_url( 'options-general.php?page=isigma&restored=' . ( $r['ok'] ? '1' : '0' ) . '&msg=' . rawurlencode( $r['message'] ) ) );
		exit;
	}

	public static function page() {
		if ( ! current_user_can( 'manage_options' ) ) {
			return;
		}
		if ( ! get_option( 'isigma_key' ) ) {
			ISigma_Auth::activate();
		}
		$key    = ISigma_Auth::key();
		$writes = '1' === (string) get_option( 'isigma_writes_allowed', '0' );
		$seen   = (int) get_option( 'isigma_last_seen', 0 );
		$rps    = ISigma_Backup::all();
		$audit  = (array) get_option( 'isigma_audit', array() );
		$toggles = array_keys( array_filter( (array) get_option( 'isigma_toggles', array() ) ) );
		?>
		<div class="wrap">
			<h1>iSigma Connector</h1>
			<?php if ( isset( $_GET['saved'] ) ) : ?><div class="notice notice-success"><p>Saved.</p></div><?php endif; ?>
			<?php if ( isset( $_GET['restored'] ) ) : ?>
				<div class="notice notice-<?php echo '1' === $_GET['restored'] ? 'success' : 'error'; ?>"><p><?php echo esc_html( wp_unslash( $_GET['msg'] ?? '' ) ); ?></p></div>
			<?php endif; ?>
			<p>Connects this site to the iSigma agent. iSigma checks the site around the clock, fixes what you allow with a restore point first, and rolls back automatically if anything breaks.</p>

			<h2>1. Connect</h2>
			<table class="form-table" role="presentation">
				<tr><th>Site address</th><td><code><?php echo esc_html( home_url() ); ?></code></td></tr>
				<tr><th>Site Key</th><td>
					<input type="text" readonly class="large-text code" id="isigma-key" value="<?php echo esc_attr( $key ); ?>" onclick="this.select()" />
					<p><button type="button" class="button" onclick="navigator.clipboard.writeText(document.getElementById('isigma-key').value);this.textContent='Copied';">Copy key</button></p>
					<p class="description">In the iSigma dashboard open your site → <strong>Connect WordPress</strong> and paste this key. Treat it like a password.</p>
				</td></tr>
				<tr><th>Status</th><td><?php echo $seen ? 'Last contact from iSigma: ' . esc_html( human_time_diff( $seen ) ) . ' ago' : 'Not connected yet'; ?></td></tr>
			</table>

			<h2>2. Permissions</h2>
			<form method="post" action="<?php echo esc_url( admin_url( 'admin-post.php' ) ); ?>">
				<input type="hidden" name="action" value="isigma_save" />
				<?php wp_nonce_field( 'isigma_save' ); ?>
				<label><input type="checkbox" name="writes_allowed" value="1" <?php checked( $writes ); ?> />
					<strong>Allow iSigma to apply fixes</strong> (updates, removing unused plugins and themes, security settings, cache and database cleanup).</label>
				<p class="description">Off = read-only: iSigma reports and recommends but cannot change anything. Every change creates a restore point listed below.</p>
				<p><label><input type="checkbox" name="regenerate" value="1" /> Generate a new Site Key (disconnects iSigma until you paste the new key)</label></p>
				<?php submit_button( 'Save' ); ?>
			</form>

			<?php if ( $toggles ) : ?>
				<h2>Active protections</h2>
				<p><?php echo esc_html( implode( ', ', array_map( function ( $t ) { return str_replace( '_', ' ', $t ); }, $toggles ) ) ); ?></p>
			<?php endif; ?>

			<?php $patches = (array) get_option( 'isigma_patches', array() ); if ( $patches ) : ?>
				<h2>Design and accessibility patches</h2>
				<p>Applied by iSigma without editing your theme. Undo any of them with its restore point below.</p>
				<ul style="list-style:disc;margin-left:20px"><?php foreach ( $patches as $p ) : ?><li><?php echo esc_html( $p['label'] ); ?></li><?php endforeach; ?></ul>
			<?php endif; ?>

			<h2>Restore points</h2>
			<?php if ( ! $rps ) : ?>
				<p>None yet. A restore point is taken before every change, including updates made by your host or in wp-admin.</p>
			<?php else : ?>
				<table class="widefat striped"><thead><tr><th>When</th><th>What</th><th>Type</th><th></th></tr></thead><tbody>
				<?php foreach ( array_slice( $rps, 0, 25 ) as $rp ) : ?>
					<tr><td><?php echo esc_html( wp_date( 'j M Y H:i', $rp['time'] ) ); ?></td><td><?php echo esc_html( $rp['label'] ); ?></td><td><?php echo esc_html( str_replace( '_', ' ', $rp['type'] ) ); ?></td>
					<td><?php if ( 'core' !== $rp['type'] ) : ?>
						<form method="post" action="<?php echo esc_url( admin_url( 'admin-post.php' ) ); ?>" onsubmit="return confirm('Restore this point?');">
							<input type="hidden" name="action" value="isigma_restore" /><input type="hidden" name="rp" value="<?php echo esc_attr( $rp['id'] ); ?>" />
							<?php wp_nonce_field( 'isigma_restore' ); ?><button class="button">Restore</button></form>
					<?php endif; ?></td></tr>
				<?php endforeach; ?>
				</tbody></table>
			<?php endif; ?>

			<h2>Activity</h2>
			<?php if ( ! $audit ) : ?><p>No actions yet.</p><?php else : ?>
				<table class="widefat striped"><thead><tr><th>When</th><th>Action</th><th>Result</th></tr></thead><tbody>
				<?php foreach ( array_slice( $audit, 0, 25 ) as $a ) : ?>
					<tr><td><?php echo esc_html( wp_date( 'j M H:i', $a['time'] ) ); ?></td><td><?php echo esc_html( $a['action'] . ' ' . $a['what'] ); ?></td>
					<td><?php echo $a['ok'] ? '✅ ' : '⚠️ '; echo esc_html( $a['message'] ); ?></td></tr>
				<?php endforeach; ?>
				</tbody></table>
			<?php endif; ?>
		</div>
		<?php
	}
}
