import type { MetadataRoute } from "next";

/**
 * Makes TRANSPIRE installable as a desktop app (Chrome/Edge "Install", Safari "Add to Dock").
 * It opens /launch, which goes to the person's workspace or to sign-in. No service worker:
 * nothing from the workspace is stored on the device.
 */
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/launch",
    name: "TRANSPIRE",
    short_name: "TRANSPIRE",
    description: "Ideate. Transform. Inspire. Employee ideas turned into governed, measurable improvement.",
    start_url: "/launch",
    scope: "/",
    display: "standalone",
    background_color: "#ffffff",
    theme_color: "#f7f9fc",
    categories: ["business", "productivity"],
    icons: [
      { src: "/brand/transpire-icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/brand/transpire-app-icon.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/brand/transpire-icon-maskable-192.png", sizes: "192x192", type: "image/png", purpose: "maskable" },
      { src: "/brand/transpire-icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    shortcuts: [
      { name: "Share an idea", url: "/launch?to=/ideas/new" },
      { name: "My inbox", url: "/launch?to=/notifications" },
    ],
  };
}
