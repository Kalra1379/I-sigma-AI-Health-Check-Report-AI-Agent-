<?php
/** Removes iSigma settings and backups when the plugin is deleted. */
if ( ! defined( 'WP_UNINSTALL_PLUGIN' ) ) {
	exit;
}
require_once __DIR__ . '/includes/class-isigma-backup.php';
$dir = get_option( 'isigma_backup_dir' );
if ( $dir ) {
	ISigma_Backup::remove_dir( trailingslashit( WP_CONTENT_DIR ) . $dir );
}
foreach ( array( 'isigma_key', 'isigma_writes_allowed', 'isigma_toggles', 'isigma_restore_points', 'isigma_changes',
	'isigma_audit', 'isigma_last_seen', 'isigma_backup_dir', 'isigma_report', 'isigma_mscan', 'isigma_mscan_last', 'isigma_fw_stats', 'isigma_patches' ) as $o ) {
	delete_option( $o );
}
