import type { Metadata } from "next";
import { ArrowLeft, KeyRound, ShieldAlert } from "lucide-react";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { RecoveryShell } from "@/components/auth/recovery-shell";
import { EnterpriseFooter } from "@/components/landing/enterprise-footer";
import styles from "./sso-unavailable.module.css";

export const metadata: Metadata = {
  title: "Microsoft sign-in unavailable | TRANSPIRE",
  description: "Microsoft single sign-on is not available for this TRANSPIRE workspace.",
};

type SSOUnavailablePageProps = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

const copy = {
  platform: {
    title: "Microsoft sign-in isn't switched on here.",
    description:
      "This TRANSPIRE environment hasn't been connected to Microsoft yet, so single sign-on can't start.",
    detail: "Sign in with your work email and password instead. If your organisation expects Microsoft sign-in, let your TRANSPIRE administrator know.",
  },
  organisation: {
    title: "Microsoft sign-in isn't active for your organisation.",
    description:
      "Your workspace hasn't finished setting up Microsoft single sign-on, so we can't send you to Microsoft yet.",
    detail: "Sign in with your work email and password for now. Your Workspace Owner can complete the setup under Admin → Sign-in.",
  },
} as const;

export default async function SSOUnavailablePage({ searchParams }: SSOUnavailablePageProps) {
  const reason = (await searchParams).reason === "organisation" ? "organisation" : "platform";
  const content = copy[reason];

  return (
    <>
      <RecoveryShell
        pageId="sso-unavailable-top"
        eyebrow="Microsoft single sign-on"
        title={content.title}
        description={content.description}
        visualLabel="Signing in to TRANSPIRE"
        visualTitle="Your work and access are safe. Only the sign-in route has changed."
        visualSteps={[
          "Use your work email and password",
          "Reset your password if you've forgotten it",
          "Ask your administrator about Microsoft sign-in",
        ]}
      >
        <div className={styles.panel}>
          <div className={styles.notice} role="status">
            <span className={styles.icon}><ShieldAlert aria-hidden="true" size={19} /></span>
            <p>{content.detail}</p>
          </div>

          <Link className={styles.primary} href="/sign-in">
            <ArrowLeft aria-hidden="true" size={17} /> Sign in with email
          </Link>
          <Link className={styles.secondary} href="/forgot-password">
            <KeyRound aria-hidden="true" size={16} /> Forgot your password?
          </Link>
        </div>
      </RecoveryShell>
      <EnterpriseFooter topHref="#sso-unavailable-top" />
    </>
  );
}
