import { clerkMiddleware, createRouteMatcher } from "@clerk/nextjs/server";

// Every app page needs a signed-in user; the landing page (/) stays public.
const isProtectedRoute = createRouteMatcher([
    "/dashboard(.*)",
    "/audio-dub(.*)",
    "/shorts(.*)",
    "/shorts-upload(.*)",
]);

export default clerkMiddleware(async (auth, req) => {
    if (isProtectedRoute(req)) {
        await auth.protect();
    }
});

export const config = {
    matcher: [
        // Skip Next.js internals and static files
        "/((?!_next|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
        "/(api|trpc)(.*)",
    ],
};
