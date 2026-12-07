<?php
/**
 * Database health and optimization.
 *
 *   analyze()          read-only: tables (size, rows, engine, overhead, owner), clutter counts,
 *                      autoloaded options with their owner, database server settings.
 *   cleanup()          deletes the selected clutter. Every deleted row is first saved to a
 *                      compressed file in the private backup folder (restore point "db_rows"),
 *                      so a cleanup can be undone in one click.
 *   optimize_tables()  OPTIMIZE TABLE on tables with reclaimable space (data is not changed).
 *   autoload_off()     stops large non-core options from loading on every page (restore point keeps
 *                      the previous autoload values).
 *   archive_tables()   renames tables left behind by plugins that are no longer installed
 *                      (reversible: renamed back by the restore point). Nothing is dropped.
 *   convert_innodb()   converts MyISAM tables to InnoDB (reversible).
 *
 * Only the queries in this file run. Table names are checked against SHOW TABLES and the
 * WordPress table prefix; ids are cast to integers. There is no way to send SQL to the Connector.
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class ISigma_Database {

	const ITEMS = array( 'revisions', 'auto_drafts', 'trashed_posts', 'spam_comments', 'trashed_comments', 'pingbacks',
		'expired_transients', 'orphan_postmeta', 'orphan_commentmeta', 'orphan_termmeta', 'orphan_usermeta',
		'orphan_relationships', 'duplicate_postmeta', 'oembed_cache', 'action_scheduler', 'wc_sessions' );

	/** Known table / option prefixes => plugin folder(s). Used to tell leftovers from tables still in use. */
	const OWNERS = array(
		'wc_' => 'woocommerce', 'woocommerce_' => 'woocommerce', 'yoast_' => 'wordpress-seo', 'wpseo' => 'wordpress-seo',
		'e_' => 'elementor', 'elementor' => 'elementor', 'wpforms' => 'wpforms-lite|wpforms', 'wfls_' => 'wordfence',
		'wfblock' => 'wordfence', 'wfconfig' => 'wordfence', 'wfcrawlers' => 'wordfence', 'wffile' => 'wordfence', 'wfhits' => 'wordfence',
		'wfhoover' => 'wordfence', 'wfissues' => 'wordfence', 'wfknownfilelist' => 'wordfence', 'wflivetraffic' => 'wordfence',
		'wflocs' => 'wordfence', 'wflogins' => 'wordfence', 'wfnotifications' => 'wordfence', 'wfpendingissues' => 'wordfence',
		'wfreversecache' => 'wordfence', 'wfsnipcache' => 'wordfence', 'wfstatus' => 'wordfence', 'wftrafficrates' => 'wordfence',
		'wfsecurityevents' => 'wordfence', 'wfwaf' => 'wordfence', 'icl_' => 'sitepress-multilingual-cms', 'rank_math' => 'seo-by-rank-math', 'gf_' => 'gravityforms',
		'rg_' => 'gravityforms', 'redirection_' => 'redirection', 'litespeed' => 'litespeed-cache',
		'wpmailsmtp_' => 'wp-mail-smtp', 'aioseo' => 'all-in-one-seo-pack', 'revslider' => 'revslider',
		'frm_' => 'formidable', 'ewwwio' => 'ewww-image-optimizer', 'tm_task' => 'wp-optimize', 'wpo_' => 'wp-optimize',
		'db7_' => 'contact-form-cfdb7', 'cf7dbplugin' => 'contact-form-7-to-database-extension', 'mailpoet' => 'mailpoet',
		'nf3_' => 'ninja-forms', 'jetpack' => 'jetpack', 'learnpress' => 'learnpress', 'bp_' => 'buddypress',
		'edd_' => 'easy-digital-downloads', 'wsal_' => 'wp-security-audit-log', 'itsec' => 'better-wp-security',
		'aiowps' => 'all-in-one-wp-security-and-firewall', 'statistics_' => 'wp-statistics', 'cmplz_' => 'complianz-gdpr',
		'burst_' => 'burst-statistics', 'newsletter' => 'newsletter', 'wpdatatables' => 'wpdatatables',
		'snippets' => 'code-snippets', 'wpfm_' => 'wp-file-manager', 'smush' => 'wp-smushit', 'wp_rocket' => 'wp-rocket',
		'wpr_rucss' => 'wp-rocket', 'wpr_above_the_fold' => 'wp-rocket', 'wpr_lcp' => 'wp-rocket', 'sbi_' => 'instagram-feed', 'cff_' => 'custom-facebook-feed',
		'ppress_' => 'wp-user-avatar', 'pmpro_' => 'paid-memberships-pro', 'tribe_' => 'the-events-calendar',
		'tec_' => 'the-events-calendar', 'wpcf7' => 'contact-form-7', 'w3tc' => 'w3-total-cache', 'updraft' => 'updraftplus', 'duplicator_pro' => 'duplicator-pro',
		'duplicator_packages' => 'duplicator',
		'ai1wm' => 'all-in-one-wp-migration', 'monsterinsights' => 'google-analytics-for-wordpress',
		'wpdiscuz' => 'wpdiscuz', 'ninja_tables' => 'ninja-tables', 'fluentform' => 'fluentform',
	);
	/** Shared by many plugins (WooCommerce, WP Mail SMTP, Rank Math…): never treated as a leftover. */
	const SHARED = array( 'actionscheduler_' );

	const MAX_ROWS_PER_ITEM = 5000;
	const MAX_BACKUP_BYTES  = 31457280; // 30 MB per cleanup run; the rest is cleaned on the next run

	// ------------------------------------------------------------------ helpers
	private static function tables_status() {
		global $wpdb;
		$rows = $wpdb->get_results( $wpdb->prepare( 'SHOW TABLE STATUS LIKE %s', $wpdb->esc_like( $wpdb->base_prefix ) . '%' ), ARRAY_A );
		$out  = array();
		foreach ( (array) $rows as $r ) {
			$out[ $r['Name'] ] = $r;
		}
		return $out;
	}

	private static function valid_table( $name, $status = null ) {
		global $wpdb;
		if ( ! is_string( $name ) || ! preg_match( '/^[A-Za-z0-9_$]{1,64}$/', $name ) || 0 !== strpos( $name, $wpdb->base_prefix ) ) {
			return false;
		}
		$status = null === $status ? self::tables_status() : $status;
		return isset( $status[ $name ] );
	}

	private static function core_tables() {
		global $wpdb;
		$core = array_values( $wpdb->tables( 'all', true ) );
		return array_flip( $core );
	}

	private static function installed() {
		if ( ! function_exists( 'get_plugins' ) ) {
			require_once ABSPATH . 'wp-admin/includes/plugin.php';
		}
		$out = array();
		foreach ( get_plugins() as $file => $data ) {
			$out[ ISigma_Inventory::slug( $file ) ] = is_plugin_active( $file ) || ( is_multisite() && is_plugin_active_for_network( $file ) );
		}
		return $out;
	}

	/** Who owns a table or option name (without prefix)? Returns array(owner, status). */
	private static function owner( $bare, $installed ) {
		$bare = strtolower( $bare );
		foreach ( self::SHARED as $s ) {
			if ( 0 === strpos( $bare, $s ) ) {
				return array( 'shared (Action Scheduler)', 'plugin' );
			}
		}
		$best = '';
		foreach ( self::OWNERS as $prefix => $slugs ) {
			if ( 0 === strpos( $bare, $prefix ) && strlen( $prefix ) > strlen( $best ) ) {
				$best = $prefix;
			}
		}
		if ( '' === $best ) {
			foreach ( $installed as $slug => $active ) {
				$s = str_replace( '-', '_', $slug );
				if ( strlen( $s ) >= 4 && 0 === strpos( $bare, $s ) ) {
					return array( $slug, $active ? 'plugin' : 'inactive' );
				}
			}
			return array( '', 'unknown' );
		}
		$slugs  = explode( '|', self::OWNERS[ $best ] );
		$status = 'leftover';
		foreach ( $slugs as $slug ) {
			if ( isset( $installed[ $slug ] ) ) {
				$status = $installed[ $slug ] ? 'plugin' : 'inactive';
				if ( 'plugin' === $status ) {
					break;
				}
			}
		}
		return array( $slugs[0], $status );
	}

	private static function recently_written( $r ) {
		$u = isset( $r['Update_time'] ) ? strtotime( (string) $r['Update_time'] ) : false;
		return $u && $u > time() - 30 * DAY_IN_SECONDS;
	}

	private static function core_option( $name ) {
		global $wpdb;
		static $core = array( 'siteurl', 'home', 'blogname', 'blogdescription', 'active_plugins', 'cron', 'rewrite_rules',
			'sidebars_widgets', 'template', 'stylesheet', 'recently_edited', 'uninstall_plugins', 'can_compress_scripts',
			'permalink_structure', 'admin_email', 'default_role', 'db_version', 'initial_db_version', 'WPLANG', 'timezone_string',
			'auto_plugin_theme_update_emails', 'recovery_keys', 'user_count', 'active_sitewide_plugins', 'nav_menu_options',
			'theme_switched', 'finished_splitting_shared_terms', 'site_icon', 'page_on_front', 'show_on_front', 'page_for_posts',
			'isigma_patches', 'isigma_toggles', 'isigma_restore_points', 'isigma_writes_allowed', 'isigma_key' );
		if ( in_array( $name, $core, true ) || $name === $wpdb->prefix . 'user_roles' ) {
			return true;
		}
		foreach ( array( 'widget_', 'theme_mods_', '_transient_', '_site_transient_', 'isigma_' ) as $p ) {
			if ( 0 === strpos( $name, $p ) ) {
				return true;
			}
		}
		return false;
	}

	private static function autoload_values() {
		return "('yes','on','auto-on','auto')";
	}

	private static function taxonomies_for_posts() {
		$out = array();
		foreach ( get_taxonomies( array(), 'objects' ) as $t ) {
			$types = (array) $t->object_type;
			if ( $types && count( array_filter( $types, 'post_type_exists' ) ) === count( $types ) && 'link_category' !== $t->name ) {
				$out[] = $t->name;
			}
		}
		return $out;
	}

	private static function in_ints( $ids ) {
		$ids = array_values( array_unique( array_map( 'intval', (array) $ids ) ) );
		return $ids ? implode( ',', $ids ) : '0';
	}

	// ------------------------------------------------------------------ analysis (read-only)
	private static function count_item( $key, $keep ) {
		global $wpdb;
		$p   = $wpdb->posts;
		$old = gmdate( 'Y-m-d H:i:s', time() - 7 * DAY_IN_SECONDS );
		switch ( $key ) {
			case 'revisions':
				return (int) $wpdb->get_var( $wpdb->prepare( "SELECT COALESCE(SUM(GREATEST(c - %d, 0)),0) FROM (SELECT COUNT(*) c FROM {$p} WHERE post_type = 'revision' GROUP BY post_parent) t", $keep ) );
			case 'auto_drafts':
				return (int) $wpdb->get_var( $wpdb->prepare( "SELECT COUNT(*) FROM {$p} WHERE post_status = 'auto-draft' AND post_date_gmt < %s", $old ) );
			case 'trashed_posts':
				return (int) $wpdb->get_var( $wpdb->prepare( "SELECT COUNT(*) FROM {$p} WHERE post_status = 'trash' AND post_modified_gmt < %s", $old ) );
			case 'spam_comments':
				return (int) $wpdb->get_var( "SELECT COUNT(*) FROM {$wpdb->comments} WHERE comment_approved = 'spam'" );
			case 'trashed_comments':
				return (int) $wpdb->get_var( "SELECT COUNT(*) FROM {$wpdb->comments} WHERE comment_approved IN ('trash','post-trashed')" );
			case 'pingbacks':
				return (int) $wpdb->get_var( "SELECT COUNT(*) FROM {$wpdb->comments} WHERE comment_type IN ('pingback','trackback')" );
			case 'expired_transients':
				return (int) $wpdb->get_var( $wpdb->prepare( "SELECT COUNT(*) FROM {$wpdb->options} WHERE (option_name LIKE %s OR option_name LIKE %s) AND option_value < %d",
					$wpdb->esc_like( '_transient_timeout_' ) . '%', $wpdb->esc_like( '_site_transient_timeout_' ) . '%', time() ) );
			case 'orphan_postmeta':
				return (int) $wpdb->get_var( "SELECT COUNT(*) FROM {$wpdb->postmeta} m LEFT JOIN {$p} x ON x.ID = m.post_id WHERE x.ID IS NULL" );
			case 'orphan_commentmeta':
				return (int) $wpdb->get_var( "SELECT COUNT(*) FROM {$wpdb->commentmeta} m LEFT JOIN {$wpdb->comments} x ON x.comment_ID = m.comment_id WHERE x.comment_ID IS NULL" );
			case 'orphan_termmeta':
				return (int) $wpdb->get_var( "SELECT COUNT(*) FROM {$wpdb->termmeta} m LEFT JOIN {$wpdb->terms} x ON x.term_id = m.term_id WHERE x.term_id IS NULL" );
			case 'orphan_usermeta':
				return (int) $wpdb->get_var( "SELECT COUNT(*) FROM {$wpdb->usermeta} m LEFT JOIN {$wpdb->users} x ON x.ID = m.user_id WHERE x.ID IS NULL" );
			case 'orphan_relationships':
				return count( self::orphan_relationship_objects( 100000 ) );
			case 'duplicate_postmeta':
				return (int) $wpdb->get_var( "SELECT COALESCE(SUM(c - 1),0) FROM (SELECT COUNT(*) c FROM {$wpdb->postmeta} GROUP BY post_id, meta_key, MD5(meta_value) HAVING c > 1) t" );
			case 'oembed_cache':
				return (int) $wpdb->get_var( $wpdb->prepare( "SELECT COUNT(*) FROM {$wpdb->postmeta} WHERE meta_key LIKE %s", $wpdb->esc_like( '_oembed_' ) . '%' ) )
					+ (int) $wpdb->get_var( "SELECT COUNT(*) FROM {$p} WHERE post_type = 'oembed_cache'" );
			case 'action_scheduler':
				$t = $wpdb->prefix . 'actionscheduler_actions';
				if ( $wpdb->get_var( $wpdb->prepare( 'SHOW TABLES LIKE %s', $t ) ) !== $t ) {
					return null;
				}
				return (int) $wpdb->get_var( $wpdb->prepare( "SELECT COUNT(*) FROM {$t} WHERE status IN ('complete','failed','canceled') AND last_attempt_gmt < %s", gmdate( 'Y-m-d H:i:s', time() - 30 * DAY_IN_SECONDS ) ) );
			case 'wc_sessions':
				$t = $wpdb->prefix . 'woocommerce_sessions';
				if ( $wpdb->get_var( $wpdb->prepare( 'SHOW TABLES LIKE %s', $t ) ) !== $t ) {
					return null;
				}
				return (int) $wpdb->get_var( $wpdb->prepare( "SELECT COUNT(*) FROM {$t} WHERE session_expiry < %d", time() ) );
		}
		return null;
	}

	private static function orphan_relationship_objects( $limit ) {
		global $wpdb;
		$tax = self::taxonomies_for_posts();
		if ( ! $tax ) {
			return array();
		}
		$in = "'" . implode( "','", array_map( 'esc_sql', $tax ) ) . "'";
		return $wpdb->get_col( $wpdb->prepare(
			"SELECT DISTINCT r.object_id FROM {$wpdb->term_relationships} r
			 JOIN {$wpdb->term_taxonomy} tt ON tt.term_taxonomy_id = r.term_taxonomy_id AND tt.taxonomy IN ({$in})
			 LEFT JOIN {$wpdb->posts} p ON p.ID = r.object_id WHERE p.ID IS NULL LIMIT %d", $limit ) );
	}

	public static function analyze( $keep = 3 ) {
		global $wpdb;
		@set_time_limit( 120 );
		$keep      = max( 0, min( 50, (int) $keep ) );
		$installed = self::installed();
		$core      = self::core_tables();
		$status    = self::tables_status();
		$tables    = array();
		$size      = 0;
		$overhead  = 0;
		foreach ( $status as $name => $r ) {
			$bare = substr( $name, strlen( $wpdb->base_prefix ) );
			$data = (float) $r['Data_length'] + (float) $r['Index_length'];
			$free = (float) $r['Data_free'];
			$size += $data;
			if ( isset( $core[ $name ] ) ) {
				$owner = array( 'WordPress', 'core' );
			} elseif ( 0 === strpos( $bare, 'isg_arch_' ) ) {
				$owner = array( 'archived by iSigma', 'archived' );
			} elseif ( is_multisite() && preg_match( '/^\d+_/', $bare ) ) {
				$owner = array( 'network site', 'core' );
			} else {
				$owner = self::owner( $bare, $installed );
				if ( 'leftover' === $owner[1] && self::recently_written( $r ) ) {
					$owner[1] = 'unknown'; // something still writes to it: never offered for archiving
				}
			}
			// InnoDB reports free space of the whole tablespace for every table in a shared file: only count it when file-per-table.
			$reclaim = ( 'InnoDB' === $r['Engine'] && $free > 0 && $free >= $data * 4 && $free > 64 * 1048576 ) ? 0 : $free;
			$overhead += $reclaim;
			$tables[] = array(
				'name'        => $name,
				'engine'      => (string) $r['Engine'],
				'rows'        => (int) $r['Rows'],
				'data_mb'     => round( (float) $r['Data_length'] / 1048576, 2 ),
				'index_mb'    => round( (float) $r['Index_length'] / 1048576, 2 ),
				'overhead_mb' => round( $reclaim / 1048576, 2 ),
				'collation'   => (string) $r['Collation'],
				'owner'       => $owner[0],
				'status'      => $owner[1],
			);
		}
		usort( $tables, function ( $a, $b ) {
			return ( $b['data_mb'] + $b['index_mb'] ) <=> ( $a['data_mb'] + $a['index_mb'] );
		} );

		$cleanup = array();
		foreach ( self::ITEMS as $k ) {
			$wpdb->suppress_errors( true );
			$big = in_array( $k, array( 'duplicate_postmeta', 'orphan_postmeta' ), true ) && isset( $status[ $wpdb->postmeta ] ) && (int) $status[ $wpdb->postmeta ]['Rows'] > 3000000;
			$cleanup[ $k ] = $big ? null : self::count_item( $k, $keep );
			$wpdb->suppress_errors( false );
		}

		$auto_total = (int) $wpdb->get_var( "SELECT COALESCE(SUM(LENGTH(option_value)),0) FROM {$wpdb->options} WHERE autoload IN " . self::autoload_values() );
		$auto_count = (int) $wpdb->get_var( "SELECT COUNT(*) FROM {$wpdb->options} WHERE autoload IN " . self::autoload_values() );
		$top        = array();
		foreach ( (array) $wpdb->get_results( "SELECT option_name, LENGTH(option_value) len FROM {$wpdb->options} WHERE autoload IN " . self::autoload_values() . ' ORDER BY len DESC LIMIT 25', ARRAY_A ) as $o ) {
			$is_core = self::core_option( $o['option_name'] );
			$own     = $is_core ? array( 'WordPress', 'core' ) : self::owner( $o['option_name'], $installed );
			$top[]   = array( 'name' => $o['option_name'], 'kb' => round( $o['len'] / 1024, 1 ), 'owner' => $own[0], 'status' => $own[1],
				'safe' => ! $is_core && $o['len'] >= 10240 );
		}

		$vars = array();
		$wpdb->suppress_errors( true );
		foreach ( array( 'innodb_buffer_pool_size', 'slow_query_log', 'max_connections', 'innodb_file_per_table', 'version_comment' ) as $v ) {
			$row = $wpdb->get_row( $wpdb->prepare( 'SHOW VARIABLES LIKE %s', $v ), ARRAY_N );
			if ( $row ) {
				$vars[ $v ] = $row[1];
			}
		}
		$wpdb->suppress_errors( false );
		$version = (string) $wpdb->get_var( 'SELECT VERSION()' );
		$innodb  = 0;
		foreach ( $tables as $t ) {
			if ( 'InnoDB' === $t['engine'] ) {
				$innodb += ( $t['data_mb'] + $t['index_mb'] );
			}
		}
		return array(
			'ok'          => true,
			'prefix'      => $wpdb->base_prefix,
			'size_mb'     => round( $size / 1048576, 2 ),
			'overhead_mb' => round( $overhead / 1048576, 2 ),
			'keep_revisions' => $keep,
			'tables'      => $tables,
			'cleanup'     => $cleanup,
			'autoload'    => array( 'total_kb' => round( $auto_total / 1024 ), 'count' => $auto_count, 'top' => $top ),
			'server'      => array(
				'type'           => false !== stripos( $version . ' ' . ( $vars['version_comment'] ?? '' ), 'mariadb' ) ? 'MariaDB' : 'MySQL',
				'version'        => preg_replace( '/-.*/', '', $version ),
				'buffer_pool_mb' => isset( $vars['innodb_buffer_pool_size'] ) ? round( (float) $vars['innodb_buffer_pool_size'] / 1048576 ) : null,
				'innodb_data_mb' => round( $innodb, 1 ),
				'slow_query_log' => isset( $vars['slow_query_log'] ) ? in_array( strtoupper( $vars['slow_query_log'] ), array( 'ON', '1' ), true ) : null,
				'max_connections' => isset( $vars['max_connections'] ) ? (int) $vars['max_connections'] : null,
				'charset'        => $wpdb->charset,
			),
			'time'        => time(),
		);
	}

	// ------------------------------------------------------------------ cleanup with full row backup
	/** Rows to delete for one item: list of array(table, where). The where clauses only contain integers or fixed text. */
	private static function plan( $key, $keep, $limit ) {
		global $wpdb;
		$p   = $wpdb->posts;
		$old = gmdate( 'Y-m-d H:i:s', time() - 7 * DAY_IN_SECONDS );
		$posts = function ( $ids, $with_comments = false ) use ( $wpdb ) {
			if ( ! $ids ) {
				return array();
			}
			$in  = self::in_ints( $ids );
			$out = array(
				array( $wpdb->postmeta, "post_id IN ({$in})" ),
				array( $wpdb->term_relationships, "object_id IN ({$in})" ),
			);
			if ( $with_comments ) {
				$cids = $wpdb->get_col( "SELECT comment_ID FROM {$wpdb->comments} WHERE comment_post_ID IN ({$in})" );
				if ( $cids ) {
					$cin   = self::in_ints( $cids );
					$out[] = array( $wpdb->commentmeta, "comment_id IN ({$cin})" );
					$out[] = array( $wpdb->comments, "comment_ID IN ({$cin})" );
				}
			}
			$out[] = array( $wpdb->posts, "ID IN ({$in})" );
			return $out;
		};
		$comments = function ( $where ) use ( $wpdb, $limit ) {
			$ids = $wpdb->get_col( $wpdb->prepare( "SELECT comment_ID FROM {$wpdb->comments} WHERE {$where} LIMIT %d", $limit ) );
			if ( ! $ids ) {
				return array();
			}
			$in = self::in_ints( $ids );
			return array( array( $wpdb->commentmeta, "comment_id IN ({$in})" ), array( $wpdb->comments, "comment_ID IN ({$in})" ) );
		};
		$meta = function ( $table, $sql ) use ( $wpdb, $limit ) {
			$ids = $wpdb->get_col( $sql . ' LIMIT ' . (int) $limit );
			$pk  = $table === $wpdb->usermeta ? 'umeta_id' : 'meta_id';
			return $ids ? array( array( $table, "{$pk} IN (" . self::in_ints( $ids ) . ')' ) ) : array();
		};
		switch ( $key ) {
			case 'revisions':
				$ids  = array();
				$seen = array();
				foreach ( (array) $wpdb->get_results( "SELECT ID, post_parent FROM {$p} WHERE post_type = 'revision' ORDER BY post_parent, post_date DESC, ID DESC LIMIT 100000", ARRAY_A ) as $r ) {
					$seen[ $r['post_parent'] ] = ( isset( $seen[ $r['post_parent'] ] ) ? $seen[ $r['post_parent'] ] : 0 ) + 1;
					if ( $seen[ $r['post_parent'] ] > $keep ) {
						$ids[] = (int) $r['ID'];
						if ( count( $ids ) >= $limit ) {
							break;
						}
					}
				}
				return $posts( $ids );
			case 'auto_drafts':
				return $posts( $wpdb->get_col( $wpdb->prepare( "SELECT ID FROM {$p} WHERE post_status = 'auto-draft' AND post_date_gmt < %s LIMIT %d", $old, $limit ) ) );
			case 'trashed_posts':
				return $posts( $wpdb->get_col( $wpdb->prepare( "SELECT ID FROM {$p} WHERE post_status = 'trash' AND post_modified_gmt < %s LIMIT %d", $old, $limit ) ), true );
			case 'spam_comments':
				return $comments( "comment_approved = 'spam'" );
			case 'trashed_comments':
				return $comments( "comment_approved IN ('trash','post-trashed')" );
			case 'pingbacks':
				return $comments( "comment_type IN ('pingback','trackback')" );
			case 'orphan_postmeta':
				return $meta( $wpdb->postmeta, "SELECT m.meta_id FROM {$wpdb->postmeta} m LEFT JOIN {$p} x ON x.ID = m.post_id WHERE x.ID IS NULL" );
			case 'orphan_commentmeta':
				return $meta( $wpdb->commentmeta, "SELECT m.meta_id FROM {$wpdb->commentmeta} m LEFT JOIN {$wpdb->comments} x ON x.comment_ID = m.comment_id WHERE x.comment_ID IS NULL" );
			case 'orphan_termmeta':
				return $meta( $wpdb->termmeta, "SELECT m.meta_id FROM {$wpdb->termmeta} m LEFT JOIN {$wpdb->terms} x ON x.term_id = m.term_id WHERE x.term_id IS NULL" );
			case 'orphan_usermeta':
				return $meta( $wpdb->usermeta, "SELECT m.umeta_id FROM {$wpdb->usermeta} m LEFT JOIN {$wpdb->users} x ON x.ID = m.user_id WHERE x.ID IS NULL" );
			case 'orphan_relationships':
				$ids = self::orphan_relationship_objects( $limit );
				$tax = self::taxonomies_for_posts();
				if ( ! $ids || ! $tax ) {
					return array();
				}
				$tt = $wpdb->get_col( "SELECT term_taxonomy_id FROM {$wpdb->term_taxonomy} WHERE taxonomy IN ('" . implode( "','", array_map( 'esc_sql', $tax ) ) . "')" );
				return array( array( $wpdb->term_relationships, 'object_id IN (' . self::in_ints( $ids ) . ') AND term_taxonomy_id IN (' . self::in_ints( $tt ) . ')' ) );
			case 'duplicate_postmeta':
				return $meta( $wpdb->postmeta, "SELECT m.meta_id FROM {$wpdb->postmeta} m JOIN (SELECT post_id, meta_key, MD5(meta_value) h, MIN(meta_id) keep_id FROM {$wpdb->postmeta} GROUP BY post_id, meta_key, MD5(meta_value) HAVING COUNT(*) > 1) d
					ON d.post_id = m.post_id AND d.meta_key = m.meta_key AND d.h = MD5(m.meta_value) AND m.meta_id <> d.keep_id" );
			case 'oembed_cache':
				$out = $meta( $wpdb->postmeta, $wpdb->prepare( "SELECT meta_id FROM {$wpdb->postmeta} WHERE meta_key LIKE %s", $wpdb->esc_like( '_oembed_' ) . '%' ) );
				return array_merge( $out, $posts( $wpdb->get_col( $wpdb->prepare( "SELECT ID FROM {$p} WHERE post_type = 'oembed_cache' LIMIT %d", $limit ) ) ) );
			case 'action_scheduler':
				$t = $wpdb->prefix . 'actionscheduler_actions';
				$l = $wpdb->prefix . 'actionscheduler_logs';
				if ( $wpdb->get_var( $wpdb->prepare( 'SHOW TABLES LIKE %s', $t ) ) !== $t ) {
					return array();
				}
				$ids = $wpdb->get_col( $wpdb->prepare( "SELECT action_id FROM {$t} WHERE status IN ('complete','failed','canceled') AND last_attempt_gmt < %s LIMIT %d", gmdate( 'Y-m-d H:i:s', time() - 30 * DAY_IN_SECONDS ), $limit ) );
				if ( ! $ids ) {
					return array();
				}
				$in  = self::in_ints( $ids );
				$out = array();
				if ( $wpdb->get_var( $wpdb->prepare( 'SHOW TABLES LIKE %s', $l ) ) === $l ) {
					$out[] = array( $l, "action_id IN ({$in})" );
				}
				$out[] = array( $t, "action_id IN ({$in})" );
				return $out;
		}
		return array();
	}

	public static function cleanup( $p ) {
		global $wpdb;
		$keep   = isset( $p['keep_revisions'] ) ? max( 0, min( 50, (int) $p['keep_revisions'] ) ) : 3;
		$items  = array_values( array_intersect( (array) ( isset( $p['items'] ) ? $p['items'] : array() ), self::ITEMS ) );
		if ( ! $items ) {
			return array( 'ok' => false, 'message' => 'Nothing selected to clean.' );
		}
		$status = self::tables_status();
		$backup = array();
		$bytes  = 0;
		$done   = array();
		$more   = false;
		$size0  = 0;
		foreach ( $status as $r ) {
			$size0 += (float) $r['Data_length'] + (float) $r['Index_length'];
		}
		foreach ( $items as $key ) {
			if ( 'expired_transients' === $key ) {
				$n = (int) self::count_item( $key, $keep );
				delete_expired_transients( true );
				$done[ $key ] = $n;
				continue;
			}
			if ( 'wc_sessions' === $key ) {
				$t = $wpdb->prefix . 'woocommerce_sessions';
				if ( self::valid_table( $t, $status ) ) {
					$done[ $key ] = (int) $wpdb->query( $wpdb->prepare( "DELETE FROM {$t} WHERE session_expiry < %d", time() ) ); // expired visitor carts: nothing to restore
				}
				continue;
			}
			if ( $bytes > self::MAX_BACKUP_BYTES ) {
				$more = true;
				break;
			}
			$n = 0;
			foreach ( self::plan( $key, $keep, self::MAX_ROWS_PER_ITEM ) as $step ) {
				list( $table, $where ) = $step;
				if ( ! self::valid_table( $table, $status ) ) {
					continue;
				}
				$rows = $wpdb->get_results( "SELECT * FROM `{$table}` WHERE {$where}", ARRAY_A );
				if ( ! $rows ) {
					continue;
				}
				foreach ( $rows as $row ) {
					$backup[ $table ][] = $row;
					$bytes += strlen( implode( '', array_map( 'strval', $row ) ) );
				}
				$deleted = (int) $wpdb->query( "DELETE FROM `{$table}` WHERE {$where}" );
				if ( $table === self::main_table( $key ) ) {
					$n += $deleted;
				}
			}
			$done[ $key ] = $n;
			if ( $n >= self::MAX_ROWS_PER_ITEM ) {
				$more = true;
			}
		}
		$rp = null;
		if ( $backup ) {
			ISigma_Backup::ensure_dir();
			$file = ISigma_Backup::dir() . '/db-' . gmdate( 'Ymd-His' ) . '-' . strtolower( wp_generate_password( 6, false, false ) ) . '.json';
			$json = wp_json_encode( $backup );
			if ( function_exists( 'gzencode' ) ) {
				$file .= '.gz';
				$json  = gzencode( $json, 6 );
			}
			if ( false === @file_put_contents( $file, $json ) ) {
				// Could not save the backup: put every row back and stop.
				self::reinsert( $backup );
				return array( 'ok' => false, 'message' => 'Could not write the database backup (disk full or no write permission). Nothing was deleted.' );
			}
			$rp = ISigma_Backup::create( 'db_rows', 'Database cleanup: ' . implode( ', ', array_keys( $done ) ), array( 'file' => $file, 'tables' => array_map( 'count', $backup ) ) );
		}
		wp_cache_flush();
		$size1 = 0;
		foreach ( self::tables_status() as $r ) {
			$size1 += (float) $r['Data_length'] + (float) $r['Index_length'];
		}
		$parts = array();
		foreach ( $done as $k => $n ) {
			$parts[] = $n . ' ' . str_replace( '_', ' ', $k );
		}
		return array(
			'ok'            => true,
			'message'       => 'Removed ' . implode( ', ', $parts ) . '.' . ( $more ? ' More remain: they are cleaned on the next run.' : '' ) . ( $rp ? ' Every removed row is saved in the restore point.' : '' ),
			'restore_point' => $rp ? $rp['id'] : null,
			'removed'       => $done,
			'more'          => $more,
			'freed_mb'      => round( max( 0, $size0 - $size1 ) / 1048576, 2 ),
		);
	}

	private static function main_table( $key ) {
		global $wpdb;
		$map = array(
			'revisions' => $wpdb->posts, 'auto_drafts' => $wpdb->posts, 'trashed_posts' => $wpdb->posts, 'oembed_cache' => $wpdb->postmeta,
			'spam_comments' => $wpdb->comments, 'trashed_comments' => $wpdb->comments, 'pingbacks' => $wpdb->comments,
			'orphan_postmeta' => $wpdb->postmeta, 'duplicate_postmeta' => $wpdb->postmeta, 'orphan_commentmeta' => $wpdb->commentmeta,
			'orphan_termmeta' => $wpdb->termmeta, 'orphan_usermeta' => $wpdb->usermeta, 'orphan_relationships' => $wpdb->term_relationships,
			'action_scheduler' => $wpdb->prefix . 'actionscheduler_actions',
		);
		return isset( $map[ $key ] ) ? $map[ $key ] : '';
	}

	private static function reinsert( $backup ) {
		global $wpdb;
		$status = self::tables_status();
		$n      = 0;
		foreach ( (array) $backup as $table => $rows ) {
			if ( ! self::valid_table( $table, $status ) ) {
				continue;
			}
			foreach ( (array) $rows as $row ) {
				if ( is_array( $row ) && false !== $wpdb->replace( $table, $row ) ) {
					$n++;
				}
			}
		}
		wp_cache_flush();
		return $n;
	}

	// ------------------------------------------------------------------ other playbooks
	public static function optimize_tables( $p ) {
		global $wpdb;
		$status = self::tables_status();
		$done   = array();
		$freed  = 0;
		foreach ( array_slice( (array) ( isset( $p['tables'] ) ? $p['tables'] : array() ), 0, 60 ) as $t ) {
			if ( ! self::valid_table( $t, $status ) ) {
				continue;
			}
			$size = (float) $status[ $t ]['Data_length'] + (float) $status[ $t ]['Index_length'];
			if ( $size > 500 * 1048576 ) {
				continue; // large tables are rebuilt by the host during a quiet window, not from here
			}
			$before = (float) $status[ $t ]['Data_free'];
			$wpdb->query( "OPTIMIZE TABLE `{$t}`" );
			$done[] = $t;
			$freed += $before;
		}
		if ( ! $done ) {
			return array( 'ok' => false, 'message' => 'No valid tables to optimize.' );
		}
		return array( 'ok' => true, 'restore_point' => null, 'message' => 'Optimized ' . count( $done ) . ' tables (about ' . round( $freed / 1048576, 1 ) . ' MB reclaimed). The data itself is unchanged.' );
	}

	public static function autoload_off( $p ) {
		global $wpdb;
		$prev = array();
		foreach ( array_slice( (array) ( isset( $p['options'] ) ? $p['options'] : array() ), 0, 50 ) as $name ) {
			$name = (string) $name;
			if ( self::core_option( $name ) ) {
				continue;
			}
			$row = $wpdb->get_row( $wpdb->prepare( "SELECT autoload, LENGTH(option_value) len FROM {$wpdb->options} WHERE option_name = %s", $name ), ARRAY_A );
			if ( ! $row || ! in_array( $row['autoload'], array( 'yes', 'on', 'auto-on', 'auto' ), true ) || (int) $row['len'] < 1024 ) {
				continue;
			}
			$prev[ $name ] = $row['autoload'];
		}
		if ( ! $prev ) {
			return array( 'ok' => false, 'message' => 'None of these options can be changed (core settings or already off).' );
		}
		$rp = ISigma_Backup::create( 'db_autoload', 'Autoload switched off for ' . count( $prev ) . ' options', array( 'options' => $prev ) );
		$off = version_compare( get_bloginfo( 'version' ), '6.6', '>=' ) ? 'off' : 'no';
		foreach ( array_keys( $prev ) as $name ) {
			$wpdb->update( $wpdb->options, array( 'autoload' => $off ), array( 'option_name' => $name ) );
		}
		wp_cache_delete( 'alloptions', 'options' );
		wp_cache_delete( 'notoptions', 'options' );
		return array( 'ok' => true, 'restore_point' => $rp['id'], 'message' => 'Stopped ' . count( $prev ) . ' large options from loading on every page. They still load when the plugin asks for them.' );
	}

	public static function archive_tables( $p ) {
		global $wpdb;
		$status    = self::tables_status();
		$installed = self::installed();
		$core      = self::core_tables();
		$renamed   = array();
		foreach ( array_slice( (array) ( isset( $p['tables'] ) ? $p['tables'] : array() ), 0, 40 ) as $t ) {
			if ( ! self::valid_table( $t, $status ) || isset( $core[ $t ] ) ) {
				continue;
			}
			$bare = substr( $t, strlen( $wpdb->base_prefix ) );
			$own  = self::owner( $bare, $installed );
			if ( 'leftover' !== $own[1] || self::recently_written( $status[ $t ] ) ) {
				continue; // only tables of plugins that are no longer installed
			}
			$to = substr( $wpdb->base_prefix . 'isg_arch_' . $bare, 0, 64 );
			if ( isset( $status[ $to ] ) ) {
				continue;
			}
			if ( false !== $wpdb->query( "RENAME TABLE `{$t}` TO `{$to}`" ) ) {
				$renamed[ $t ] = $to;
			}
		}
		if ( ! $renamed ) {
			return array( 'ok' => false, 'message' => 'None of these tables can be archived (still used, core, or not found).' );
		}
		$rp = ISigma_Backup::create( 'db_rename', 'Archived ' . count( $renamed ) . ' leftover tables', array( 'renamed' => $renamed ) );
		return array( 'ok' => true, 'restore_point' => $rp['id'], 'message' => 'Archived ' . count( $renamed ) . ' tables left by removed plugins (renamed with the prefix isg_arch_, nothing deleted). Delete them yourself after 30 days if nothing needed them.' );
	}

	public static function convert_innodb( $p ) {
		global $wpdb;
		$status = self::tables_status();
		$done   = array();
		$errors = array();
		foreach ( array_slice( (array) ( isset( $p['tables'] ) ? $p['tables'] : array() ), 0, 40 ) as $t ) {
			if ( ! self::valid_table( $t, $status ) || 'MyISAM' !== $status[ $t ]['Engine'] ) {
				continue;
			}
			if ( (float) $status[ $t ]['Data_length'] > 500 * 1048576 ) {
				continue;
			}
			if ( false === $wpdb->query( "ALTER TABLE `{$t}` ENGINE=InnoDB" ) ) {
				$errors[] = $t;
			} else {
				$done[] = $t;
			}
		}
		if ( ! $done ) {
			return array( 'ok' => false, 'message' => 'No tables were converted' . ( $errors ? ': ' . implode( ', ', $errors ) : '.' ) );
		}
		$rp = ISigma_Backup::create( 'db_engine', 'Converted ' . count( $done ) . ' tables to InnoDB', array( 'tables' => $done, 'from' => 'MyISAM' ) );
		return array( 'ok' => true, 'restore_point' => $rp['id'], 'message' => 'Converted ' . count( $done ) . ' tables to InnoDB.' . ( $errors ? ' Not converted: ' . implode( ', ', $errors ) : '' ) );
	}

	// ------------------------------------------------------------------ restore points
	public static function restore( $rp ) {
		global $wpdb;
		$d = $rp['data'];
		switch ( $rp['type'] ) {
			case 'db_rows':
				if ( empty( $d['file'] ) || ! file_exists( $d['file'] ) ) {
					return array( 'ok' => false, 'message' => 'The database backup file is missing.' );
				}
				$raw = file_get_contents( $d['file'] );
				if ( '.gz' === substr( $d['file'], -3 ) ) {
					$raw = function_exists( 'gzdecode' ) ? gzdecode( $raw ) : false;
				}
				$backup = json_decode( (string) $raw, true );
				if ( ! is_array( $backup ) ) {
					return array( 'ok' => false, 'message' => 'The database backup file cannot be read.' );
				}
				$n = self::reinsert( $backup );
				return array( 'ok' => true, 'message' => 'Put back ' . $n . ' database rows.' );
			case 'db_autoload':
				foreach ( (array) $d['options'] as $name => $val ) {
					$wpdb->update( $wpdb->options, array( 'autoload' => $val ), array( 'option_name' => $name ) );
				}
				wp_cache_delete( 'alloptions', 'options' );
				return array( 'ok' => true, 'message' => 'Autoload restored for ' . count( (array) $d['options'] ) . ' options.' );
			case 'db_rename':
				$status = self::tables_status();
				$n      = 0;
				foreach ( (array) $d['renamed'] as $from => $to ) {
					if ( self::valid_table( $to, $status ) && ! isset( $status[ $from ] ) && preg_match( '/^[A-Za-z0-9_$]{1,64}$/', $from ) ) {
						$n += false !== $wpdb->query( "RENAME TABLE `{$to}` TO `{$from}`" ) ? 1 : 0;
					}
				}
				return array( 'ok' => $n > 0, 'message' => 'Renamed back ' . $n . ' tables.' );
			case 'db_engine':
				$status = self::tables_status();
				foreach ( (array) $d['tables'] as $t ) {
					if ( self::valid_table( $t, $status ) ) {
						$wpdb->query( "ALTER TABLE `{$t}` ENGINE=MyISAM" );
					}
				}
				return array( 'ok' => true, 'message' => 'Tables converted back to MyISAM.' );
		}
		return array( 'ok' => false, 'message' => 'Unknown database restore point.' );
	}
}
