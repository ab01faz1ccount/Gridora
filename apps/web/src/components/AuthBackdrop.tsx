import { ThemeToggle } from "./ThemeToggle";
import { ThinkingOrb } from "./ThinkingOrb";
import type { OrbState } from "./orb";

/** The orb state that follows a sign-in style request: settled and green on success, red and shaking on failure. */
export function orbOf(m: { isSuccess: boolean; isError: boolean }): OrbState {
  return m.isSuccess ? "success" : m.isError ? "error" : "idle";
}

/** The animated background behind the sign-in / change-password window. */
export function AuthBackdrop({ state, toggle = false }: { state: OrbState; toggle?: boolean }) {
  return (
    <>
      <div className="auth-backdrop" aria-hidden="true">
        <ThinkingOrb state={state} size={900} />
      </div>
      {toggle ? <div className="auth-theme"><ThemeToggle /></div> : null}
    </>
  );
}
