import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "AutoInfra: bearing condition monitoring", template: "%s | AutoInfra" },
  description:
    "Bearing condition monitoring for maintenance teams: anomaly detection, risk scoring, cited manual guidance and incident reports, on the NASA IMS bearing run.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
