import { Ionicons } from "@expo/vector-icons";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import MoneyText from "../components/MoneyText";
import { useCashPosition } from "../services/queries/cashPosition";
import { colors } from "../theme/colors";
import { pageStyle, useIsWide } from "../theme/layout";
import { calmSummary, daysUntil } from "../utils/calm";
import { formatIsoDay } from "../utils/dates";

/** One calm answer instead of the full plan: is everything covered, and how
 *  much can I spend today. No lists, no alerts. */
export default function CalmScreen() {
  const { data, isLoading, isError, refetch } = useCashPosition();
  const isWide = useIsWide();

  if (isLoading) {
    return (
      <View style={styles.centered}>
        <ActivityIndicator color={colors.primary} />
      </View>
    );
  }
  if (isError || !data) {
    return (
      <Pressable style={styles.centered} onPress={() => refetch()}>
        <Text style={styles.muted}>No pude calcularlo. Toca para reintentar.</Text>
      </Pressable>
    );
  }

  const calm = calmSummary(data);
  const covered = calm.state === "covered";
  const a = data.allowance;
  const nextWindow = data.windows[1];
  const nextIncomeName = nextWindow?.income_names?.[0];
  const days = a ? daysUntil(a.next_payday, data.today) : null;
  const left = a ? Number(a.left_today) : 0;

  return (
    <ScrollView style={styles.root} contentContainerStyle={[styles.content, isWide && pageStyle]}>
      <View style={[styles.hero, { backgroundColor: covered ? colors.successSoft : colors.warningSoft }]}>
        <Ionicons
          name={covered ? "checkmark-circle" : "alert-circle"}
          size={44}
          color={covered ? colors.success : colors.warning}
        />
        <Text style={styles.headline}>
          {covered
            ? a
              ? `Todo cubierto hasta el ${formatIsoDay(a.next_payday)}`
              : "Todo cubierto por ahora"
            : "Hay algo para mirar una vez"}
        </Text>
        {!covered &&
          calm.reasons.map((r) => (
            <Text key={r} style={styles.reason}>
              {r}
            </Text>
          ))}
        {covered && <Text style={styles.sub}>No tienes nada vencido ni nada que falte pagar antes.</Text>}
      </View>

      {a && (
        <View style={styles.card}>
          <Text style={styles.label}>{a.over || left < 0 ? "Hoy ya te pasaste" : "Hoy puedes gastar"}</Text>
          <MoneyText
            value={a.over || left < 0 ? Math.abs(left) : left}
            size="xl"
            style={styles.big}
            negative={a.over || left < 0}
          />
          <Text style={styles.sub}>
            {a.over || left < 0
              ? "Mañana empieza de nuevo: tu cupo diario sigue siendo el mismo."
              : "Si hoy no pasas de ahí, no hay nada más que revisar."}
          </Text>
        </View>
      )}

      <View style={styles.card}>
        {a && (
          <Row label={`Por día hasta el ${formatIsoDay(a.next_payday)}`} value={<MoneyText value={a.per_day} size="md" />} />
        )}
        {nextIncomeName && nextWindow && (
          <Row
            label={`Próximo ingreso: ${nextIncomeName.replace(/\s*\(.*\)$/, "")}`}
            value={
              <Text style={styles.rowValue}>
                {days !== null ? (days <= 0 ? "hoy" : days === 1 ? "mañana" : `en ${days} días`) : ""}
              </Text>
            }
          />
        )}
      </View>

      <Text style={styles.footer}>
        {covered ? "Ya hiciste lo que había que hacer. Puedes cerrar la app." : "Lo demás puede esperar a tu revisión semanal."}
      </Text>
    </ScrollView>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <View style={styles.row}>
      <Text style={styles.rowLabel}>{label}</Text>
      {value}
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background },
  content: { padding: 20, gap: 16 },
  centered: { flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.background },
  muted: { color: colors.textSecondary, fontSize: 14 },
  hero: { borderRadius: 20, padding: 24, alignItems: "center", gap: 10 },
  headline: { fontSize: 22, fontWeight: "700", color: colors.textPrimary, textAlign: "center" },
  reason: { fontSize: 14, color: colors.textPrimary, textAlign: "center" },
  sub: { fontSize: 14, color: colors.textSecondary, textAlign: "center", lineHeight: 20 },
  card: {
    backgroundColor: colors.surface,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 20,
    gap: 8,
    alignItems: "center",
  },
  label: { fontSize: 14, color: colors.textSecondary },
  big: { fontSize: 38, fontWeight: "800" },
  row: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", alignSelf: "stretch", paddingVertical: 4 },
  rowLabel: { fontSize: 14, color: colors.textSecondary, flexShrink: 1, paddingRight: 12 },
  rowValue: { fontSize: 14, color: colors.textPrimary, fontWeight: "600" },
  footer: { textAlign: "center", color: colors.textSecondary, fontSize: 14, marginTop: 8 },
});
