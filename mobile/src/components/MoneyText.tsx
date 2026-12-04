import { useState } from "react";
import { StyleSheet, Text, TextProps } from "react-native";

import { colors } from "../theme/colors";
import { formatCOP } from "../utils/currency";

type Props = TextProps & {
  value: number | string | null | undefined;
  signed?: boolean;
  positive?: boolean;
  negative?: boolean;
  size?: "sm" | "md" | "lg" | "xl";
  /** Shows "$ ••••••" instead of the amount. Hovering it (web) or holding
   *  it (touch) reveals it while the pointer/finger stays there. */
  masked?: boolean;
};

const SIZES: Record<NonNullable<Props["size"]>, number> = {
  sm: 12, md: 14, lg: 18, xl: 26,
};

const MASK = "$ ••••••";

export default function MoneyText({
  value, signed = false, positive = false, negative = false, size = "md", masked = false,
  style, ...rest
}: Props) {
  const [peek, setPeek] = useState(false);
  const text = formatCOP(value);
  const n = typeof value === "string" ? Number(value) : (value ?? 0);
  const prefix = negative ? "-" : signed && n > 0 ? "+" : "";
  const hidden = masked && !peek;
  const color = hidden
    ? colors.textSecondary
    : negative
      ? colors.danger
      : positive
        ? colors.success
        : colors.textPrimary;
  const peekProps = masked
    ? {
        onPointerEnter: () => setPeek(true),
        onPointerLeave: () => setPeek(false),
        onPressIn: () => setPeek(true),
        onPressOut: () => setPeek(false),
      }
    : {};
  return (
    <Text
      {...rest}
      {...peekProps}
      style={[styles.base, { fontSize: SIZES[size], color }, style, hidden && styles.hidden]}
    >
      {hidden ? MASK : `${prefix}${text}`}
    </Text>
  );
}

const styles = StyleSheet.create({
  // tabular-nums keeps digit columns aligned in lists and prevents
  // layout shift when values update.
  base: { fontWeight: "700", fontVariant: ["tabular-nums"] },
  hidden: { color: colors.textSecondary, letterSpacing: 1 },
});
