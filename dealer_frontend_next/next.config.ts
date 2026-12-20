import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Flask's blueprints require the trailing slash on their root routes
  // (e.g. /admin/pos/, /admin/equipment/) and redirect to add it back if
  // missing. Next.js's own default (trailingSlash: false) strips it before
  // the rewrite below ever proxies the request, which fights Flask's
  // redirect forever. Matching Flask's convention here breaks that loop.
  trailingSlash: true,
  async rewrites() {
    return [
      {
        source: '/api/:path*',
        destination: 'http://web:5000/api/:path*', // Proxy to Backend
      },
      {
        source: '/static/:path*',
        destination: 'http://web:5000/static/:path*', // Proxy Static Assets (Logos)
      },
      // Exact-match rules for the six blueprint roots below, which Flask
      // requires to end in a trailing slash. Must come before the /admin/:path*
      // wildcard below: that pattern's :path* capture drops trailing slashes when
      // building the destination, so Flask always sees the no-slash form, issues
      // its own redirect to add it back, and the client's retry hits the same
      // lossy rewrite again - an infinite loop. An exact string match has no
      // capture group to lose the slash from.
      {
        source: '/admin/pos/',
        destination: 'http://web:5000/admin/pos/',
      },
      {
        source: '/admin/service-tickets/',
        destination: 'http://web:5000/admin/service-tickets/',
      },
      {
        source: '/admin/equipment/',
        destination: 'http://web:5000/admin/equipment/',
      },
      {
        source: '/admin/purchasing/',
        destination: 'http://web:5000/admin/purchasing/',
      },
      {
        source: '/admin/rental/',
        destination: 'http://web:5000/admin/rental/',
      },
      {
        source: '/admin/qb-export/',
        destination: 'http://web:5000/admin/qb-export/',
      },
      {
        source: '/admin/:path*',
        destination: 'http://web:5000/admin/:path*', // Proxy Admin Routes
      },
      {
        source: '/auth/:path*', // Also auth routes if not under admin
        destination: 'http://web:5000/auth/:path*',
      },
      {
        source: '/dashboard/:path*', // In case dashboard works this way
        destination: 'http://web:5000/dashboard/:path*',
      },
      { // Catch-all for other flask modules if they aren't prefixed with /api or /admin?
        // Actually, main routes like /login, /logout are under auth -> /auth
        // Dashboard is usually /marketing/dashboard -> /marketing
        source: '/marketing/:path*',
        destination: 'http://web:5000/marketing/:path*',
      },
      {
        source: '/super_admin/:path*',
        destination: 'http://web:5000/super_admin/:path*',
      },
      {
        source: '/settings/:path*',
        destination: 'http://web:5000/settings/:path*',
      },
      {
        source: '/dealers/:path*',
        destination: 'http://web:5000/dealers/:path*',
      },
      {
        source: '/cases/:path*',
        destination: 'http://web:5000/cases/:path*',
      },
      // units_bp has no url_prefix and NONE of its routes - not even its own
      // bare index (@units_bp.route('/units'), confirmed in app/modules/units/
      // routes.py) - have a trailing slash. trailingSlash:true above always
      // normalizes a bare /units request to /units/ before any rewrite runs,
      // and (confirmed by testing - an exact-match rule attempting the usual
      // POS-style fix here did NOT work the way that pattern does for routes
      // that WANT a trailing slash) the wildcard below hands Flask that
      // dangling slash as-is on an empty capture. Rather than fight the
      // rewrite engine on this one edge case, index() itself is marked
      // strict_slashes=False so Flask just accepts both forms.
      {
        source: '/units/:path*',
        destination: 'http://web:5000/units/:path*',
      }
    ];
  },
};

export default nextConfig;
