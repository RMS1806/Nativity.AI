import type { Metadata, Viewport } from "next";
import { ClerkProvider } from "@clerk/nextjs";
import {
  Geist,
  Geist_Mono,
  Noto_Sans_Bengali,
  Noto_Sans_Devanagari,
  Noto_Sans_Tamil,
  Noto_Sans_Telugu,
} from "next/font/google";
import { Toaster } from "sonner";
import "./globals.css";

const geist = Geist({ subsets: ["latin"], variable: "--font-geist" });
const geistMono = Geist_Mono({ subsets: ["latin"], variable: "--font-geist-mono" });

// Indic scripts: only downloaded when a page actually shows those characters.
const deva = Noto_Sans_Devanagari({ subsets: ["devanagari"], variable: "--font-indic-deva", preload: false });
const taml = Noto_Sans_Tamil({ subsets: ["tamil"], variable: "--font-indic-taml", preload: false });
const beng = Noto_Sans_Bengali({ subsets: ["bengali"], variable: "--font-indic-beng", preload: false });
const telu = Noto_Sans_Telugu({ subsets: ["telugu"], variable: "--font-indic-telu", preload: false });

export const metadata: Metadata = {
  title: {
    default: "Nativity.Ai: AI dubbing for Indian creators",
    template: "%s · Nativity.Ai",
  },
  description:
    "Dub your videos into Hindi, Tamil, Bengali, Telugu, Marathi, Gujarati, Kannada, Malayalam and Urdu. Idioms adapted, every line timed to the speaker, with YouTube audio tracks, subtitles and Shorts.",
  openGraph: {
    title: "Nativity.Ai: AI dubbing for Indian creators",
    description:
      "Dub your videos into nine Indian languages, timed to the speaker.",
    type: "website",
  },
};

export const viewport: Viewport = {
  themeColor: "#2a1418",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <ClerkProvider
      appearance={{
        variables: {
          colorPrimary: "#f0b9a6",
          colorTextOnPrimaryBackground: "#2a1418",
          colorBackground: "#341a1f",
          colorInputBackground: "#2f171b",
          colorInputText: "#f6ece8",
          colorText: "#f6ece8",
          colorTextSecondary: "#c7a9a8",
          colorNeutral: "#f6ece8",
          colorDanger: "#ff9f94",
          borderRadius: "8px",
          fontFamily: "var(--font-geist), system-ui, sans-serif",
        },
      }}
    >
      <html
        lang="en"
        className={`${geist.variable} ${geistMono.variable} ${deva.variable} ${taml.variable} ${beng.variable} ${telu.variable}`}
      >
        <body className="min-h-dvh">
          {children}
          <Toaster
            position="bottom-right"
            theme="dark"
            toastOptions={{
              style: {
                fontFamily: "var(--font-geist), system-ui, sans-serif",
                borderRadius: "10px",
                border: "1px solid #4a2830",
                background: "#341a1f",
                color: "#f6ece8",
              },
            }}
          />
        </body>
      </html>
    </ClerkProvider>
  );
}
