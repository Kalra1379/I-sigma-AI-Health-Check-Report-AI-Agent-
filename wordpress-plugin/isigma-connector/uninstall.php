<?php
/** Removes iSigma settings and backups when the plugin is deleted. */
if ( ! defined( 'WP_UNINSTALL_PLUGIN' ) ) {
	exit;
}
require_once __DIR__ . '/includes/class-isigma-backup.php';
// remove the firewall early loader and the uploads rule written by iSigma
$mu = ( defined( 'WPMU_PLUGIN_DIR' ) ? WPMU_PLUGIN_DIR : WP_CONTENT_DIR . '/mu-plugins' ) . '/0-isigma-firewall.php';
if ( file_exists( $mu ) ) {
	@unlink( $mu );
}
$up = wp_get_upload_dir();
if ( file_exists( $up['basedir'] . '/.htaccess' ) ) {
	require_once ABSPATH . 'wp-admin/includes/misc.php';
	insert_with_markers( $up['basedir'] . '/.htaccess', 'iSigma', array() );
}
$dir = get_option( 'isigma_backup_dir' );
if ( $dir ) {
	ISigma_Backup::remove_dir( trailingslashit( WP_CONTENT_DIR ) . $dir );
}
foreach ( array( 'isigma_key', 'isigma_writes_allowed', 'isigma_toggles', 'isigma_restore_points', 'isigma_changes',
	'isigma_audit', 'isigma_last_seen', 'isigma_backup_dir', 'isigma_report', 'isigma_mscan', 'isigma_mscan_last', 'isigma_fw_stats', 'isigma_patches',
	'isigma_trusted_proxy', 'isigma_ip_allowlist', 'isigma_last_ip', 'isigma_admin_baseline', 'isigma_synced_ver' ) as $o ) {
	delete_option( $o );
}
