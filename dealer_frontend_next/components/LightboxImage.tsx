'use client';

import { useState } from 'react';

// Click a thumbnail to pop it up at ~3/4 of the viewport instead of opening
// the raw file in a new tab - used for the marketing page's product
// screenshots, where a full-size image in its own tab was "a lot."
export default function LightboxImage({ src, alt, className }: { src: string; alt: string; className?: string }) {
    const [open, setOpen] = useState(false);

    return (
        <>
            <img
                src={src}
                alt={alt}
                className={`${className || ''} cursor-zoom-in`}
                onClick={() => setOpen(true)}
            />
            {open && (
                <div
                    className="fixed inset-0 bg-black/80 z-50 flex items-center justify-center p-6"
                    onClick={() => setOpen(false)}
                >
                    <img
                        src={src}
                        alt={alt}
                        className="max-w-[75vw] max-h-[75vh] w-auto h-auto rounded-lg shadow-2xl"
                        onClick={(e) => e.stopPropagation()}
                    />
                    <button
                        onClick={() => setOpen(false)}
                        aria-label="Close"
                        className="absolute top-6 right-6 text-white text-4xl leading-none hover:text-gray-300"
                    >
                        &times;
                    </button>
                </div>
            )}
        </>
    );
}
