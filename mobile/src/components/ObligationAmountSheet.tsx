import BottomSheet, { BottomSheetTextInput, BottomSheetView } from "./sheet";
import { useEffect, useMemo, useRef, useState } from "react";
import { Keyboard, Pressable, StyleSheet, Text } from "react-native";

import {
  plainName,
  useSetObligationAmount,
  type PositionLine,
} from "../services/queries/cashPosition";
import { colors } from "../theme/colors";
import { Alert } from "../utils/alert";
import { formatCOP, formatCOPInput, parseCOP, toCOPInput } from "../utils/currency";
import { formatIsoDay } from "../utils/dates";
import { useWebSheet } from "./useWebSheet";

type Props = {
  line: PositionLine | null;
  onClose: () => void;
};

/** Type how much this month's bill is (the electricity, a hand-typed
 *  debt's installment). Varying bills are never guessed: until this is
 *  saved the plan reserves the last known amount and keeps asking. */
export default function ObligationAmountSheet({ line, onClose }: Props) {
  const sheetRef = useRef<BottomSheet>(null);
  const sheet = useWebSheet(line !== null);
  const snapPoints = useMemo(() => ["45%"], []);
  const save = useSetObligationAmount();
  const [amount, setAmount] = useState("");

  useEffect(() => {
    // Already typed: start from it, to fix it. Not yet: start empty.
    setAmount(line && !line.needs_amount ? toCOPInput(line.total) : "");
    if (line !== null) sheetRef.current?.expand();
    else sheetRef.current?.close();
  }, [line]);

  function handleSave() {
    if (!line?.ref) return;
    const value = parseCOP(amount);
    if (value <= 0) {
      Alert.alert("Monto inválido", "Escribe cuánto llegó a pagar este mes.");
      return;
    }
    Keyboard.dismiss();
    save.mutate(
      { ref: line.ref, amount: value },
      {
        onSuccess: onClose,
        onError: (e) =>
          Alert.alert("Error", e instanceof Error ? e.message : "No se pudo guardar el monto."),
      },
    );
  }

  if (!sheet.mounted) return null;

  return (
    <BottomSheet
      ref={sheetRef}
      index={-1}
      snapPoints={snapPoints}
      enablePanDownToClose
      onClose={onClose}
      backgroundStyle={styles.bg}
      handleIndicatorStyle={styles.handle}
      {...sheet.props}
    >
      <BottomSheetView style={styles.body}>
        <Text style={styles.title}>Monto · {line ? plainName(line.name) : ""}</Text>
        {line ? (
          <Text style={styles.hint}>
            {line.due ? `Vence el ${formatIsoDay(line.due)}. ` : ""}
            {line.needs_amount
              ? `Mientras no lo escribas aparto ${formatCOP(line.total)}, lo último que sé.`
              : "Ya lo escribiste; puedes corregirlo."}
          </Text>
        ) : null}
        <Text style={styles.label}>Cuánto es este mes (COP)</Text>
        <BottomSheetTextInput
          style={styles.input}
          placeholder={line ? toCOPInput(line.total) : "0"}
          placeholderTextColor={colors.textSecondary}
          value={amount}
          onChangeText={(v) => setAmount(formatCOPInput(v))}
          keyboardType="numeric"
          inputMode="numeric"
          autoFocus
        />
        <Pressable
          style={[styles.saveBtn, save.isPending && { opacity: 0.5 }]}
          disabled={save.isPending}
          onPress={handleSave}
        >
          <Text style={styles.saveText}>{save.isPending ? "Guardando..." : "Guardar monto"}</Text>
        </Pressable>
      </BottomSheetView>
    </BottomSheet>
  );
}

const styles = StyleSheet.create({
  bg: { backgroundColor: colors.surface },
  handle: { backgroundColor: colors.border },
  body: { padding: 16, paddingBottom: 32 },
  title: { color: colors.textPrimary, fontSize: 16, fontWeight: "600", marginBottom: 6 },
  hint: { color: colors.textSecondary, fontSize: 12, lineHeight: 17, marginBottom: 14 },
  label: {
    color: colors.textSecondary,
    fontSize: 10,
    textTransform: "uppercase",
    letterSpacing: 0.5,
    marginBottom: 6,
  },
  input: {
    backgroundColor: colors.background,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    padding: 12,
    fontSize: 14,
    color: colors.textPrimary,
    marginBottom: 10,
  },
  saveBtn: { backgroundColor: colors.primary, padding: 14, borderRadius: 8, alignItems: "center" },
  saveText: { color: "#fff", fontWeight: "600", fontSize: 14 },
});
