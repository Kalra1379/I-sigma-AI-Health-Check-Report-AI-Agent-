=== iSigma Connector ===
Contributors: isigma
Tags: maintenance, security, updates, monitoring, performance
Requires at least: 6.0
Tested up to: 7.1
Requires PHP: 7.4
Stable tag: 1.4.0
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

Security: every request must be signed with this site's key (HMAC-SHA256, 5-minute window, replay protection).
Fixes are off until you tick "Allow iSigma to apply fixes". The Connector cannot run arbitrary code.
