'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useState } from 'react';
import { UserButton, useUser } from '@clerk/nextjs';
import { FolderOpen, Menu, Plus, Scissors, X } from 'lucide-react';
import { buttonClass } from '@/components/ui';
import { Logo } from '@/components/logo';
import { cn } from '@/lib/format';

const NAV = [
    { href: '/projects', label: 'Projects', icon: FolderOpen },
    { href: '/shorts', label: 'Shorts', icon: Scissors },
];

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
    const pathname = usePathname();
    return (
        <nav className="flex flex-col gap-0.5" aria-label="Main">
            {NAV.map(({ href, label, icon: Icon }) => {
                const active = pathname === href || pathname.startsWith(href + '/');
                return (
                    <Link
                        key={href}
                        href={href}
                        onClick={onNavigate}
                        aria-current={active ? 'page' : undefined}
                        className={cn(
                            'flex h-9 items-center gap-2.5 rounded-[var(--radius-control)] px-2.5 text-sm transition-colors duration-150',
                            active ? 'bg-sunken font-medium text-ink' : 'text-ink-2 hover:bg-sunken/70 hover:text-ink',
                        )}
                    >
                        <Icon className={cn('size-[18px]', active ? 'text-ink' : 'text-ink-3')} strokeWidth={1.75} aria-hidden />
                        {label}
                    </Link>
                );
            })}
        </nav>
    );
}

function Account() {
    const { user } = useUser();
    return (
        <div className="flex items-center gap-2.5 px-1">
            <UserButton appearance={{ elements: { avatarBox: 'size-8' } }} />
            <div className="min-w-0 leading-tight">
                <div className="truncate text-sm font-medium">{user?.firstName || user?.username || 'Account'}</div>
                <div className="truncate text-xs text-ink-3">{user?.primaryEmailAddress?.emailAddress}</div>
            </div>
        </div>
    );
}

export function AppShell({ children }: { children: React.ReactNode }) {
    const pathname = usePathname();
    // The menu belongs to the page it was opened on, so navigating closes it.
    const [openOn, setOpenOn] = useState<string | null>(null);
    const menuOpen = openOn === pathname;
    const setMenuOpen = (open: boolean | ((v: boolean) => boolean)) =>
        setOpenOn((typeof open === 'function' ? open(menuOpen) : open) ? pathname : null);

    return (
        <div className="min-h-dvh lg:pl-[248px]">
            <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-panel focus:px-3 focus:py-2 focus:shadow-[var(--shadow-overlay)]">
                Skip to content
            </a>

            {/* Desktop sidebar */}
            <aside className="fixed inset-y-0 left-0 hidden w-[248px] flex-col border-r border-line bg-panel px-3 py-4 lg:flex">
                <Link href="/projects" aria-label="Nativity.Ai projects" className="mb-6 self-start px-2.5"><Logo /></Link>
                <Link href="/new" className={buttonClass('primary', 'md', 'mb-5 w-full justify-start px-3')}>
                    <Plus className="size-4" aria-hidden /> New dub
                </Link>
                <NavLinks />
                <div className="mt-auto border-t border-line pt-4"><Account /></div>
            </aside>

            {/* Mobile top bar */}
            <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-panel/95 px-4 backdrop-blur lg:hidden">
                <Link href="/projects" aria-label="Nativity.Ai projects"><Logo /></Link>
                <div className="flex items-center gap-2">
                    <Link href="/new" className={buttonClass('primary', 'sm')}><Plus className="size-4" aria-hidden />New dub</Link>
                    <button
                        type="button"
                        onClick={() => setMenuOpen((v) => !v)}
                        aria-expanded={menuOpen}
                        aria-controls="mobile-menu"
                        aria-label={menuOpen ? 'Close menu' : 'Open menu'}
                        className="grid size-10 place-items-center rounded-[var(--radius-control)] text-ink-2 hover:bg-sunken"
                    >
                        {menuOpen ? <X className="size-5" /> : <Menu className="size-5" />}
                    </button>
                </div>
            </header>
            {menuOpen && (
                <div id="mobile-menu" className="fixed inset-x-0 top-14 bottom-0 z-20 flex flex-col bg-panel px-4 py-4 lg:hidden">
                    <NavLinks onNavigate={() => setMenuOpen(false)} />
                    <div className="mt-auto border-t border-line pt-4"><Account /></div>
                </div>
            )}

            <main id="main" className="mx-auto w-full max-w-[1120px] px-4 py-8 sm:px-8 lg:py-10">
                {children}
            </main>
        </div>
    );
}
