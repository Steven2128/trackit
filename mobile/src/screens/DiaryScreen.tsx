import { useFocusEffect } from "@react-navigation/native";
import { useCallback, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";

import MoneyText from "../components/MoneyText";
import { useDiary, useSetDayNote, type DiaryDay } from "../services/queries/diary";
import { colors } from "../theme/colors";
import { pageStyle } from "../theme/layout";
import { Alert } from "../utils/alert";
import { getCategory } from "../utils/categories";
import { formatIsoDay } from "../utils/dates";

const groupLabel = (key: string) => (key === "otros" ? "Otros" : getCategory(key).label);

/** The fortnight day by day: what each day took against its cap. */
export default function DiaryScreen() {
  const { data, isLoading, isError, refetch, isRefetching } = useDiary();
  // Tabs stay mounted: refresh when coming back after logging an expense.
  useFocusEffect(
    useCallback(() => {
      refetch();
    }, [refetch]),
  );

  if (isLoading) {
    return (
      <View style={styles.centered}>
        <ActivityIndicator size="large" color={colors.primary} />
      </View>
    );
  }
  if (isError || !data) {
    return (
      <Pressable style={styles.centered} onPress={() => refetch()}>
        <Text style={styles.muted}>No pudimos cargar el diario. Toca para reintentar.</Text>
      </Pressable>
    );
  }

  const cap = data.cap_per_day === null ? null : Number(data.cap_per_day);
  const balance = data.balance === null ? null : Number(data.balance);

  return (
    <ScrollView
      style={styles.root}
      contentContainerStyle={[styles.content, pageStyle]}
      keyboardShouldPersistTaps="handled"
      refreshControl={
        <RefreshControl refreshing={isRefetching} onRefresh={refetch} tintColor={colors.primary} />
      }
    >
      <View style={styles.card}>
        <Text style={styles.kicker}>
          Quincena {formatIsoDay(data.start)} – {formatIsoDay(data.end)}
        </Text>
        {balance === null ? (
          <Text style={styles.muted}>
            Pon topes en Presupuesto para ver cuánto puedes gastar cada día.
          </Text>
        ) : (
          <>
            <Text style={styles.muted}>{balance < 0 ? "Vas pasado por" : "Vas ahorrando"}</Text>
            <MoneyText
              value={Math.abs(balance)}
              size="xl"
              style={{ color: balance < 0 ? colors.danger : colors.success }}
            />
            <Text style={styles.muted}>
              Tope por día: <MoneyText value={data.cap_per_day!} size="sm" /> (según tus
              presupuestos del mes)
            </Text>
          </>
        )}
        {data.gustos ? (
          <Text style={styles.muted}>
            Gustos de la quincena: te quedan <MoneyText value={data.gustos.left} size="sm" /> de{" "}
            <MoneyText value={data.gustos.limit} size="sm" />
          </Text>
        ) : null}
        {Number(data.sobre) > 0 ? (
          <Text style={styles.muted}>
            Sobre de mercado entregado: <MoneyText value={data.sobre} size="sm" />
          </Text>
        ) : null}
      </View>

      {data.days.map((d) => (
        <DayCard key={d.day} day={d} cap={cap} />
      ))}
    </ScrollView>
  );
}

function DayCard({ day, cap }: { day: DiaryDay; cap: number | null }) {
  const [draft, setDraft] = useState<string | null>(null);
  const save = useSetDayNote();
  const total = Number(day.total);
  const over = cap !== null && total > cap;

  function submit() {
    if (draft === null) return;
    save.mutate(
      { day: day.day, note: draft },
      {
        onSuccess: () => setDraft(null),
        onError: () => Alert.alert("Error", "No se pudo guardar la nota."),
      },
    );
  }

  return (
    <View style={styles.card}>
      <View style={styles.row}>
        <Text style={styles.day}>{formatIsoDay(day.day)}</Text>
        <MoneyText value={total} size="md" style={over ? { color: colors.danger } : undefined} />
      </View>
      {cap !== null && cap > 0 ? (
        <View style={styles.track}>
          <View
            style={[
              styles.fill,
              {
                width: `${Math.min(100, (total / cap) * 100)}%`,
                backgroundColor: over ? colors.danger : colors.success,
              },
            ]}
          />
        </View>
      ) : null}
      {Object.entries(day.groups).map(([key, value]) => (
        <View key={key} style={styles.row}>
          <Text style={styles.muted}>{groupLabel(key)}</Text>
          <MoneyText value={value} size="sm" />
        </View>
      ))}
      {Object.entries(day.fixed ?? {}).map(([key, value]) => (
        <View key={key} style={styles.row}>
          <Text style={styles.muted}>{groupLabel(key)} · fijo, no cuenta en el tope</Text>
          <MoneyText value={value} size="sm" style={styles.muted} />
        </View>
      ))}
      {draft === null ? (
        <Pressable onPress={() => setDraft(day.note ?? "")} hitSlop={6}>
          <Text style={day.note ? styles.note : styles.addNote}>
            {day.note ?? "+ Agregar nota"}
          </Text>
        </Pressable>
      ) : (
        <View style={styles.row}>
          <TextInput
            style={styles.input}
            value={draft}
            onChangeText={setDraft}
            onSubmitEditing={submit}
            placeholder="¿Qué pasó este día?"
            placeholderTextColor={colors.textSecondary}
            maxLength={500}
            autoFocus
          />
          <Pressable onPress={submit} disabled={save.isPending} hitSlop={8}>
            <Text style={styles.save}>Guardar</Text>
          </Pressable>
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background },
  content: { padding: 16, paddingBottom: 32, gap: 8 },
  centered: {
    flex: 1,
    backgroundColor: colors.background,
    alignItems: "center",
    justifyContent: "center",
    padding: 24,
  },
  card: { backgroundColor: colors.surface, borderRadius: 12, padding: 14, gap: 6 },
  kicker: {
    color: colors.textSecondary,
    fontSize: 11,
    textTransform: "uppercase",
    letterSpacing: 0.6,
  },
  muted: { color: colors.textSecondary, fontSize: 12 },
  row: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 },
  day: { color: colors.textPrimary, fontSize: 15, fontWeight: "600" },
  track: { height: 6, borderRadius: 3, backgroundColor: colors.background, overflow: "hidden" },
  fill: { height: 6, borderRadius: 3 },
  note: { color: colors.textPrimary, fontSize: 13, fontStyle: "italic" },
  addNote: { color: colors.primary, fontSize: 12, fontWeight: "600" },
  input: {
    flex: 1,
    backgroundColor: colors.background,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    padding: 8,
    fontSize: 13,
    color: colors.textPrimary,
  },
  save: { color: colors.primary, fontSize: 13, fontWeight: "700" },
});
