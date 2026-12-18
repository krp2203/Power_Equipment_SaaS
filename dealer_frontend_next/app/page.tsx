import type { Metadata } from 'next';
import { headers } from 'next/headers';
import { getDealerConfig } from '@/lib/api';
import BrandCarousel from '@/components/BrandCarousel';
import AdvertisementCarousel from '@/components/AdvertisementCarousel';
import FeaturedInventory from '@/components/FeaturedInventory';
import FinancingBar from '@/components/FinancingBar';
import MarketingHome from '@/components/MarketingHome';

export const dynamic = 'force-dynamic';

// DealerDeck branding (title + favicon) only for the Master org's marketing
// page below - an empty object here falls back to layout.tsx's defaults for
// every real dealer, so this never touches any dealer's own site/favicon.
export async function generateMetadata(): Promise<Metadata> {
  const config = await getDealerConfig();
  if (config.slug === 'demo') {
    return {
      title: 'DealerDeck - The OPE Suite',
      icons: {
        icon: [
          { url: '/dealerdeck/favicon.svg', type: 'image/svg+xml' },
          { url: '/dealerdeck/favicon-32.png', sizes: '32x32' },
        ],
        apple: '/dealerdeck/apple-touch-icon.png',
      },
    };
  }
  return {};
}

export default async function Home() {
  const config = await getDealerConfig();

  // bentcrankshaft.com itself (the Master org, slug 'demo') is the fallback
  // tenant for the bare root domain, reserved subdomains, and unmapped
  // hosts (see app/__init__.py's load_tenant_context/g.is_main_domain on
  // the Flask side) - it was never a real dealer, so it gets the actual
  // SaaS marketing/trial-signup page instead of the normal dealer
  // homepage below. Never true for any real dealer's own subdomain or
  // custom domain.
  if (config.slug === 'demo') {
    return <MarketingHome />;
  }

  const primaryColor = config.theme.primaryColor || '#2563EB';

  // Fetch advertisements from API
  let advertisements = [];
  try {
    // Determine if we're in a .local (test) environment by checking the request host
    const headersList = await headers();
    const requestHost = headersList.get('host') || '';
    const isTestEnv = requestHost.includes('.local') || requestHost.includes('localhost');

    const response = await fetch(`http://web:5000/api/v1/advertisements?slug=${config.slug}`, {
      headers: {
        'Host': config.slug ? `${config.slug}.bentcrankshaft.${isTestEnv ? 'local' : 'com'}` : 'localhost',
        'X-Dealer-Slug': config.slug || '',
        'X-Environment': isTestEnv ? 'local' : 'production',
      },
    });
    if (response.ok) {
      advertisements = await response.json();
    }
  } catch (error) {
    console.error('Failed to fetch advertisements:', error);
  }

  // Fallbacks for customization
  const heroTitle = config.theme.hero_title || `Welcome to ${config.name}`;
  const heroTagline = config.theme.hero_tagline || "Your Premium Destination for Power Equipment, Parts, and Service.";

  return (
    <div className="flex flex-col min-h-screen">
      {/* Brand Carousel */}
      {(config.theme.brandLogos || config.theme.brand_logos) && Object.keys(config.theme.brandLogos || config.theme.brand_logos || {}).length > 0 && (
        <BrandCarousel logos={config.theme.brandLogos || config.theme.brand_logos} logoUrls={config.theme.brandLogoUrls} />
      )}

      {/* Advertisement Carousel */}
      {advertisements && advertisements.length > 0 && (
        <AdvertisementCarousel advertisements={advertisements} />
      )}

      {/* Financing bar - only renders once a dealer has an active lender */}
      <FinancingBar />

      {/* Featured Inventory (closeout / special price / new arrivals) */}
      <FeaturedInventory />
    </div>
  );
}
