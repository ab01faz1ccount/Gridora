import { isValidElement, type ButtonHTMLAttributes } from "react";
import { Icon } from "./Icon";

export type ButtonVariant = "primary" | "secondary" | "danger" | "ghost";
export type ButtonSize = "sm" | "md" | "lg";

export function Button({
  variant = "secondary",
  size = "md",
  icon = false,
  type = "button",
  className = "",
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; size?: ButtonSize; icon?: boolean }) {
  // a button whose only content is an icon is an icon button: square, centred
  const iconOnly = icon || (isValidElement(children) && children.type === Icon);
  const cls = ["btn", `btn-${variant}`, size === "md" ? "" : `btn-${size}`, iconOnly ? "btn-icon" : "", className]
    .filter(Boolean)
    .join(" ");
  return <button type={type} className={cls} {...rest}>{children}</button>;
}
