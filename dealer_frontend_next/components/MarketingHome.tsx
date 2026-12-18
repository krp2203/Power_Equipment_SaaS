// The real SaaS pitch page for bentcrankshaft.com itself (the Master org's
// domain) - rendered instead of the normal dealer homepage whenever
// app/page.tsx detects the Master org (config.slug === 'demo'). Never
// shown on any real dealer's own subdomain/custom domain.
//
// Screenshot slots below are intentionally placeholders (dashed border,
// "[Add screenshot: ...]" label) rather than real images - this session
// has no browser/screenshot tool available, so Kenneth is dropping in
// real captures from Pennsburg Power Equipment's live site afterward.
// Swap each <ScreenshotSlot> for a real <img> once those exist.

function ScreenshotSlot({ label, aspect = 'aspect-video' }: { label: string; aspect?: string }) {
    return (
        <div className={`${aspect} w-full rounded-xl border-2 border-dashed border-gray-300 bg-gray-50 flex items-center justify-center text-gray-400 text-sm p-4 text-center`}>
            [Add screenshot: {label}]
        </div>
    );
}

const FEATURES = [
    {
        icon: '📦',
        title: 'Parts & Whole-Goods Inventory',
        text: "Track every part and unit in one place. Customers search by manufacturer, part number, or keyword right from your public site - no more phone tag for 'do you have this in stock?'",
    },
    {
        icon: '💳',
        title: 'Point of Sale',
        text: 'Ring up counter sales, pull from real-time stock, and keep service tickets and invoices connected to the same inventory - nothing to reconcile by hand at the end of the day.',
    },
    {
        icon: '🚚',
        title: 'Purchasing & Vendors',
        text: 'Build purchase orders from your vendors, receive shipments against them, and watch stock levels update automatically - special orders from a sale or service ticket drop onto the right PO on their own.',
    },
    {
        icon: '📣',
        title: 'Marketing, Built In',
        text: "Turn any part or whole good you already have in inventory into a Facebook post or a homepage banner ad in a couple of clicks - no re-uploading photos, no separate tools to manage.",
    },
    {
        icon: '🔧',
        title: 'Service Tickets & Cases',
        text: 'Track repairs from intake to pickup, log labor and parts used, and keep a full history tied to the customer and the unit - not scattered across sticky notes and spreadsheets.',
    },
    {
        icon: '🌐',
        title: 'Your Own Branded Website',
        text: "A real public website at your own domain - inventory, parts lookup, financing, rentals, service - that updates itself as your back-office data changes, not a second system to keep in sync.",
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
            <div className="bg-gray-900 text-gray-300 text-sm">
                <div className="max-w-6xl mx-auto px-4 py-3 flex justify-end">
                    <a href="/auth/login/" className="hover:text-white transition-colors">Log In</a>
                </div>
            </div>

            {/* Hero */}
            <section className="bg-gray-900 text-white">
                <div className="max-w-6xl mx-auto px-4 py-20 text-center">
                    <h1 className="text-4xl md:text-5xl font-extrabold tracking-tight mb-4">
                        Everything your dealership needs, in one place.
                    </h1>
                    <p className="text-lg md:text-xl text-gray-300 max-w-2xl mx-auto mb-8">
                        Inventory, point of sale, purchasing, service tickets, and a real public
                        website for your dealership - built for power equipment dealers, not
                        retrofitted from something generic.
                    </p>
                    <a
                        href="/auth/signup/"
                        className="inline-block bg-blue-600 hover:bg-blue-700 text-white font-bold text-lg px-8 py-4 rounded-xl transition-colors"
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
                <ScreenshotSlot label="Pennsburg Power Equipment dealer homepage" aspect="aspect-[16/9]" />
            </section>

            {/* Features */}
            <section className="max-w-6xl mx-auto px-4 py-12">
                <h2 className="text-3xl font-bold text-center mb-12">Everything, actually connected</h2>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-8">
                    {FEATURES.map((f) => (
                        <div key={f.title} className="border rounded-xl p-6">
                            <div className="text-3xl mb-3">{f.icon}</div>
                            <h3 className="font-bold text-lg mb-2">{f.title}</h3>
                            <p className="text-gray-600 text-sm">{f.text}</p>
                        </div>
                    ))}
                </div>
            </section>

            {/* Product screenshots */}
            <section className="max-w-6xl mx-auto px-4 py-12 grid grid-cols-1 md:grid-cols-2 gap-8">
                <div>
                    <ScreenshotSlot label="Pennsburg parts/inventory listing" />
                    <p className="text-center text-sm text-gray-500 mt-3">Your public inventory, always up to date.</p>
                </div>
                <div>
                    <ScreenshotSlot label="Admin dashboard (e.g. Marketing or Inventory page)" />
                    <p className="text-center text-sm text-gray-500 mt-3">The same dashboard dealers run their whole business from.</p>
                </div>
            </section>

            {/* Pricing */}
            <section className="bg-gray-50 border-y">
                <div className="max-w-3xl mx-auto px-4 py-16 text-center">
                    <h2 className="text-3xl font-bold mb-4">Simple, upfront pricing</h2>
                    <div className="bg-white border rounded-2xl shadow-sm p-10 inline-block">
                        <div className="text-5xl font-black mb-1">$49<span className="text-xl font-medium text-gray-500">/mo</span></div>
                        <div className="text-gray-500 mb-6">+ a one-time $199 setup fee</div>
                        <ul className="text-left text-gray-700 space-y-2 mb-8">
                            <li>✓ Full platform access - inventory, POS, purchasing, service, marketing</li>
                            <li>✓ Your own branded public website</li>
                            <li>✓ 30-day free trial, cancel anytime before it ends</li>
                            <li>✓ No charge today - billed automatically when your trial ends</li>
                        </ul>
                        <a
                            href="/auth/signup/"
                            className="block bg-blue-600 hover:bg-blue-700 text-white font-bold text-lg px-8 py-4 rounded-xl transition-colors"
                        >
                            Start Your 30-Day Free Trial
                        </a>
                    </div>
                </div>
            </section>

            <footer className="text-center text-sm text-gray-400 py-8">
                Power Equipment SaaS - built for dealers, by people who've run a parts counter.
            </footer>
        </div>
    );
}
