<?php
/**
 * Plugin Name:       iSigma Connector
 * Plugin URI:        https://github.com/
 * Description:       Connects this site to the iSigma AI site-reliability agent: inventory and health reporting, verified fixes (updates, unused plugin and theme removal, hardening, cache cleanup, database optimization with row-level backups) with restore points and one-click rollback. Every request is signed; nothing changes unless you allow fixes.
 * Version:           1.5.0
 * Requires at least: 6.0
 * Requires PHP:      7.4
 * Author:            iSigma
 * License:           GPL-2.0-or-later
 * Text Domain:       isigma-connector
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

define( 'ISIGMA_VERSION', '1.5.0' );
define( 'ISIGMA_FILE', __FILE__ );
define( 'ISIGMA_DIR', plugin_dir_path( __FILE__ ) );

require_once ISIGMA_DIR . 'includes/class-isigma-auth.php';
require_once ISIGMA_DIR . 'includes/class-isigma-backup.php';
require_once ISIGMA_DIR . 'includes/class-isigma-hardening.php';
require_once ISIGMA_DIR . 'includes/class-isigma-inventory.php';
require_once ISIGMA_DIR . 'includes/class-isigma-changes.php';
require_once ISIGMA_DIR . 'includes/class-isigma-playbooks.php';
require_once ISIGMA_DIR . 'includes/class-isigma-malware.php';
require_once ISIGMA_DIR . 'includes/class-isigma-firewall.php';
require_once ISIGMA_DIR . 'includes/class-isigma-patches.php';
require_once ISIGMA_DIR . 'includes/class-isigma-database.php';
require_once ISIGMA_DIR . 'includes/class-isigma-native.php';
require_once ISIGMA_DIR . 'includes/class-isigma-integrations.php';
require_once ISIGMA_DIR . 'includes/class-isigma-api.php';
require_once ISIGMA_DIR . 'includes/class-isigma-admin.php';

register_activation_hook( __FILE__, array( 'ISigma_Auth', 'activate' ) );
register_deactivation_hook( __FILE__, function () {
	$mu = ISigma_Firewall::mu_path();
	if ( file_exists( $mu ) ) {
		@unlink( $mu ); // the early firewall loader belongs to this plugin
	}
	delete_option( 'isigma_synced_ver' );
} );

// Settings that must apply as early as possible (before themes and other plugins run).
ISigma_Hardening::early();
// Firewall: already ran from the must-use loader when present; otherwise now, before later plugins load.
ISigma_Firewall::early();

add_action( 'plugins_loaded', array( 'ISigma_Hardening', 'init' ), 0 );
add_action( 'plugins_loaded', array( 'ISigma_Firewall', 'init' ), 0 );
add_action( 'wp', array( 'ISigma_Patches', 'init' ) );
add_action( 'rest_api_init', array( 'ISigma_API', 'register' ) );
ISigma_Changes::init();
ISigma_Admin::init();
