=== iSigma Connector ===
Contributors: isigma
Tags: maintenance, security, updates, monitoring, performance
Requires at least: 6.0
Tested up to: 7.1
Requires PHP: 7.4
Stable tag: 1.5.0
License: GPLv2 or later

Connects your site to the iSigma AI site-reliability agent.

== Description ==

* Reports core, plugin and theme versions and available updates, including inactive (unused) plugins and themes.
* Reports internal health: PHP version, debug settings, admin accounts, database bloat, overdue cron jobs, disk space.
* Applies allowlisted fixes when you allow it: updates, removing unused plugins/themes, security headers,
  XML-RPC off, user enumeration blocked, version hiding, lazy loading, cache and database cleanup and more.
* Database optimization: removes old revisions, auto-drafts, trash, spam, expired transients, orphaned and duplicate
  metadata, old Action Scheduler logs and expired WooCommerce sessions; optimizes tables; stops large leftover options
  from autoloading; archives tables left by removed plugins; converts MyISAM to InnoDB. Every deleted row is saved
  first, so each cleanup can be undone.
* Native fixes (1.4): design and accessibility fixes are written into WordPress itself: the element's own
  setting in Elementor (that element only, never a global colour) or WordPress Additional CSS in a marked block.
* Works with the plugins you already use: reads Wordfence's open scan issues, detects security, image and cache
  plugins, and optimizes oversized images with WordPress's own image editor (originals backed up).
* Takes a restore point before every change, including updates by your host or in wp-admin,
  and can restore any of them from Settings → iSigma Connector.

Security: every request must be signed with this site's key (HMAC-SHA256 over method, route, query and body;
5-minute window; replay protection; optional IP allowlist).
Fixes are off until you tick "Allow iSigma to apply fixes". The Connector cannot run arbitrary code.

== Changelog ==

= 1.5.0 =
* Firewall: strict check of iSigma's own route (path + valid signature, never a query string); inspects JSON / REST bodies and cookies; decodes values up to three times; blocks PHP uploads; runs before other plugins from a must-use loader.
* Login protection: REMOTE_ADDR by default (proxy headers only when chosen in settings); covers XML-RPC and application passwords; XML-RPC multicall off; one error message for wrong username or password.
* Malware scan: wp-config.php, root .htaccess and .user.ini; minified JS; large files (first and last 256 KB); new signatures (@include with escaped paths, image / CSS includes, visitor-chosen functions, droppers, goto obfuscation, auto_prepend_file); database in batches without a fixed limit, Elementor / ACF post meta, hidden and new administrators, suspicious scheduled tasks; unreadable folders no longer stop the scan.
* Authentication: signature v2 covers the HTTP method and query string; strict timestamp check; optional IP allowlist.
* New setting: stop PHP from running in the uploads folder.
