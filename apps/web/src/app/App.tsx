import { useEffect } from "react";
import { useSession } from "@/api/hooks";
import { AccountPage } from "@/features/auth/AccountPage";
import { LoginPage } from "@/features/auth/LoginPage";
import { WorkbookPage } from "@/features/workbook/WorkbookPage";
import { WorkspaceDetailPage } from "@/features/workspaces/WorkspaceDetailPage";
import { ChartPage } from "@/features/charts/ChartPage";
import { DesignPage } from "@/features/design/DesignPage";
import { HomePage } from "@/features/home/HomePage";
import { WorkspacesPage } from "@/features/workspaces/WorkspacesPage";
import { Toasts } from "@/components/Toasts";
import { applyDocumentLocale, useT } from "@/i18n";
import { usePrefs } from "@/state/prefs";
import { SharedPage } from "@/features/shared/SharedPage";
import { isKnownSignedInPath, isSharedPath, parseRoute } from "./routes";
import { navigate, usePath } from "./router";
import { Shell } from "./Shell";

export function App() {
  const t = useT();
  const locale = usePrefs((s) => s.locale);
  const session = useSession();
  const path = usePath();
  const signedIn = Boolean(session.data);

  useEffect(() => applyDocumentLocale(locale), [locale]);

  // Routes: signed out -> /login; signed in -> /home.
  useEffect(() => {
    if (session.isPending || isSharedPath(path)) return;
    if (!signedIn && path !== "/login") navigate("/login", true);
    if (signedIn && !isKnownSignedInPath(path)) navigate("/home", true);
  }, [session.isPending, signedIn, path]);

  let body;
  const shared = parseRoute(path);
  if (shared.name === "shared") body = <SharedPage token={shared.token} />;
  else if (session.isPending) body = <p className="content">{t("common.loading")}</p>;
  else if (!signedIn) body = <LoginPage />;
  else {
    const route = parseRoute(path);
    body = (
      <Shell wide={route.name === "workbook" || route.name === "chart"}>
        {route.name === "workbook" ? <WorkbookPage id={route.id} />
          : route.name === "chart" ? <ChartPage workbookId={route.id} chartId={route.chartId} />
          : route.name === "account" ? <AccountPage />
          : route.name === "design" ? <DesignPage />
          : route.name === "workspace" ? <WorkspaceDetailPage id={route.id} />
          : route.name === "workspaces" ? <WorkspacesPage />
          : <HomePage />}
      </Shell>
    );
  }

  return (
    <>
      {body}
      <Toasts />
    </>
  );
}
