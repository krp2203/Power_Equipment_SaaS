// The real SaaS pitch page for bentcrankshaft.com itself (the Master org's
// domain) - rendered instead of the normal dealer homepage whenever
// app/page.tsx detects the Master org (config.slug === 'demo'). Never
// shown on any real dealer's own subdomain/custom domain.
//
// Branding: DealerDeck logo/colors/font (public/dealerdeck/, from the
// dealerdeck-logo.zip brand kit) - logo and dark-transparent variant
// pick is based on each section's ACTUAL background color (not the
// kit's literal "header=light" rule, since this page's own header/top
// bar is dark-themed, not light). Page wording is unchanged - branding
// only, per Kenneth's instruction.
//
// Screenshots are all real captures of Ken's Mowers (Kenneth's own org) -
// deliberately not Pennsburg's: the live "See it in action" link below
// points there instead, but Kenneth didn't want a third party's actual
// site standing in as this page's own product screenshots. All three
// images live in public/site-assets/.

import { Montserrat } from 'next/font/google';
import LightboxImage from './LightboxImage';

// Scoped to this component only (next/font generates its own CSS class) -
// doesn't touch the rest of the app's font, which stays Inter per
// Kenneth's instruction to only change branding, not other sites' type.
const montserrat = Montserrat({ subsets: ['latin'], weight: ['700', '800'] });

// Real dealer sites to showcase as live proof - only ones Kenneth's
// explicitly OK naming publicly here. Add more as they come online;
// each just needs a name, live URL, and a one-line description.
const EXAMPLE_SITES = [
    {
        name: 'Pennsburg Power Equipment',
        url: 'https://pennsburgpowerequipment.com/',
        text: 'Sales, parts, service, and rentals - all on one site.',
    },
    {
        name: "Ken's Mowers",
        url: 'https://kens-mowers.bentcrankshaft.com/',
        text: 'Full inventory, parts lookup, and online ordering built right in.',
    },
];

// Included cards first, add-ons after - rendered in this literal order
// (not sorted at render time) so the split in the array matches the split
// on the page.
const FEATURES = [
    {
        icon: '📦',
        title: 'Parts & Whole-Goods Inventory',
        text: "Track every part and unit in one place. Customers search by manufacturer, part number, or keyword right from your public site - no more phone tag for 'do you have this in stock?'",
    },
    {
        icon: '🖼️',
        title: 'Website Banners',
        text: "Turn any part or whole good you already have in inventory into a homepage banner ad in a couple of clicks - no re-uploading photos, no separate tools to manage.",
    },
    {
        icon: '🌐',
        title: 'Your Own Branded Website',
        text: "A real public website at your own domain - inventory, parts lookup, financing, rentals, service - that updates itself as your back-office data changes, not a second system to keep in sync.",
    },
    {
        icon: '💳',
        title: 'Point of Sale',
        text: 'Ring up counter sales and invoice customers, manage purchasing and vendor relationships, and track service tickets from intake to pickup - one connected system covering sales, purchasing, and service, not four separate tools to reconcile by hand.',
        addon: true,
    },
    {
        icon: '🚜',
        title: 'Equipment Rentals',
        text: 'List rental equipment with hourly/daily/weekly rates and deposits, and let customers request a time right from your site - no separate rental booking tool to juggle.',
        addon: true,
    },
    {
        icon: '👍',
        title: 'Facebook Posting',
        text: "Post that same inventory straight to your Facebook page too, one click, no re-uploading. Still in development - limited availability right now.",
        addon: true,
        comingSoon: true,
    },
];

export default function MarketingHome() {
    return (
        <div className="flex flex-col min-h-screen bg-white text-gray-900">
            {/* Minimal top bar - this page has no dealer Header/Nav (see
                app/layout.tsx), so this is the only way to reach /auth/login
                from here at all: both for an existing dealer who lands here
                by mistake, and for super-admin access (org 1 IS the
                super-admin tenant, logging in here is how that's reached). */}
            <div className="bg-[#13171B] text-gray-300 text-sm">
                <div className="max-w-6xl mx-auto px-4 py-4 grid grid-cols-3 items-center">
                    <div />
                    <img src="/dealerdeck/dealerdeck-logo-dark-transparent.svg" alt="DealerDeck" className="h-12 mx-auto" />
                    <a href="/auth/login" className="hover:text-white transition-colors justify-self-end">Log In</a>
                </div>
            </div>

            {/* Hero */}
            <section className="bg-[#13171B] text-white">
                <div className="max-w-6xl mx-auto px-4 py-20 text-center">
                    <h1 className={`${montserrat.className} font-extrabold text-4xl md:text-5xl tracking-tight mb-4`}>
                        Everything your dealership needs, in one place.
                    </h1>
                    <p className="text-lg md:text-xl text-gray-300 max-w-2xl mx-auto mb-8">
                        Inventory, point of sale, purchasing, service tickets, and a real public
                        website for your dealership - built for power equipment dealers, not
                        retrofitted from something generic.
                    </p>
                    <a
                        href="/auth/signup"
                        className="inline-block bg-[#F26B12] hover:brightness-110 text-white font-bold text-lg px-8 py-4 rounded-xl transition-all"
                    >
                        Start Your 30-Day Free Trial
                    </a>
                    <p className="text-sm text-gray-400 mt-3">
                        Card required to start - nothing charged until your trial ends.
                    </p>
                </div>
            </section>

            {/* Hero screenshot */}
            <section className="max-w-5xl mx-auto px-4 -mt-10 mb-16">
                <img
                    src="/site-assets/kens-mowers-homepage.webp"
                    alt="Ken's Mowers' dealer homepage, built on this platform"
                    className="w-full rounded-xl border shadow-lg"
                />
            </section>

            {/* Features */}
            <section className="max-w-6xl mx-auto px-4 py-12">
                <h2 className={`${montserrat.className} font-bold text-3xl text-center mb-12`}>Everything, actually connected</h2>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-8">
                    {FEATURES.map((f) => (
                        <div key={f.title} className="border rounded-xl p-6 relative">
                            <span className={`absolute top-4 right-4 text-xs font-bold rounded-full px-2 py-0.5 border ${f.addon
                                ? 'text-[#C24E03] bg-orange-50 border-orange-200'
                                : 'text-green-700 bg-green-50 border-green-200'
                                }`}>
                                {f.addon && f.comingSoon ? 'Add-on · Coming Soon' : f.addon ? 'Add-on' : 'Included'}
                            </span>
                            <div className="text-3xl mb-3">{f.icon}</div>
                            <h3 className={`${montserrat.className} font-bold text-lg mb-2`}>{f.title}</h3>
                            <p className="text-gray-600 text-sm">{f.text}</p>
                        </div>
                    ))}
                </div>
                <p className="text-center text-sm text-gray-400 mt-6">
                    &ldquo;Add-on&rdquo; features aren&apos;t included in the base plan - ask about pricing when you sign up.
                    &ldquo;Coming Soon&rdquo; features aren&apos;t generally available yet.
                </p>
            </section>

            {/* Product screenshots */}
            <section className="max-w-6xl mx-auto px-4 py-12 grid grid-cols-1 md:grid-cols-2 gap-8">
                <div>
                    <LightboxImage
                        src="/site-assets/kens-mowers-inventory.webp"
                        alt="Ken's Mowers' public inventory listing"
                        className="w-full rounded-xl border shadow-sm bg-gray-50"
                    />
                    <p className="text-center text-sm text-gray-500 mt-3">Your public inventory, always up to date. <span className="text-gray-400">(click to enlarge)</span></p>
                </div>
                <div>
                    <LightboxImage
                        src="/site-assets/kens-mowers-admin.png"
                        alt="Ken's Mowers' admin Dealer Control Center dashboard"
                        className="w-full rounded-xl border shadow-sm bg-gray-50"
                    />
                    <p className="text-center text-sm text-gray-500 mt-3">The same dashboard dealers run their whole business from. <span className="text-gray-400">(click to enlarge)</span></p>
                </div>
            </section>

            {/* Live examples */}
            <section className="max-w-6xl mx-auto px-4 py-12">
                <h2 className={`${montserrat.className} font-bold text-3xl text-center mb-2`}>See it in action</h2>
                <p className="text-center text-gray-500 mb-10">Real dealers, running on this platform right now.</p>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6 max-w-3xl mx-auto">
                    {EXAMPLE_SITES.map((site) => (
                        <a
                            key={site.url}
                            href={site.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="border rounded-xl p-6 hover:shadow-md hover:border-[#E85D04] transition-all block"
                        >
                            <h3 className={`${montserrat.className} font-bold text-lg mb-1`}>{site.name}</h3>
                            <p className="text-gray-600 text-sm mb-3">{site.text}</p>
                            <span className="text-[#C24E03] text-sm font-medium">Visit site →</span>
                        </a>
                    ))}
                </div>
            </section>

            {/* Pricing */}
            <section className="bg-gray-50 border-y">
                <div className="max-w-3xl mx-auto px-4 py-16 text-center">
                    <h2 className={`${montserrat.className} font-bold text-3xl mb-4`}>Simple, upfront pricing</h2>
                    <div className="bg-white border rounded-2xl shadow-sm p-10 inline-block">
                        <div className="text-sm font-bold text-gray-500 uppercase tracking-wide mb-1">Starting at</div>
                        <div className="text-5xl font-black mb-1">$49<span className="text-xl font-medium text-gray-500">/mo</span></div>
                        <div className="text-gray-500 mb-6">+ a one-time $199 setup fee</div>
                        <ul className="text-left text-gray-700 space-y-2 mb-8">
                            <li>✓ Inventory, your own branded website, and website banners - included</li>
                            <li>✓ Point of Sale and Rentals available as add-ons (see above)</li>
                            <li>✓ 30-day free trial with every add-on unlocked, so you can try it all before deciding what to keep</li>
                            <li>✓ No charge today - billed automatically for whatever you keep when your trial ends</li>
                        </ul>
                        <a
                            href="/auth/signup"
                            className="block bg-[#E85D04] hover:brightness-110 text-white font-bold text-lg px-8 py-4 rounded-xl transition-all"
                        >
                            Start Your 30-Day Free Trial
                        </a>
                    </div>
                </div>
            </section>

            <footer className="bg-[#13171B] text-center text-sm text-gray-400 py-10">
                <img src="/dealerdeck/dealerdeck-logo-dark-transparent.svg" alt="DealerDeck" className="h-8 mx-auto mb-4" />
                DealerDeck - built for dealers, by people who've run a parts counter.
            </footer>
        </div>
    );
}
