import { Ionicons } from "@expo/vector-icons";
import { useRef, useState } from "react";
import {
  ActivityIndicator,
  FlatList,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";

import {
  coachErrorMessage,
  useCoachChat,
  type CoachMessage,
} from "../services/queries/coach";
import { colors } from "../theme/colors";
import { pageStyle, useIsWide } from "../theme/layout";

const CHECK_IN = "Hacé el check-in de mi quincena: cuánto entró, cuánto falta pagar, cuánto es libre de verdad, cómo voy con el gasto diario y qué debería hacer.";
const DID_I_OVERSPEND = "¿Me pasé? Compará mi gasto con los presupuestos y con lo que puedo gastar por día, y decime qué categorías pesan más.";

export default function CoachScreen() {
  const [messages, setMessages] = useState<CoachMessage[]>([]);
  const [input, setInput] = useState("");
  const [buying, setBuying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const chat = useCoachChat();
  const listRef = useRef<FlatList<CoachMessage>>(null);
  const isWide = useIsWide();

  const send = (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || chat.isPending) return;
    const next: CoachMessage[] = [...messages, { role: "user", content: trimmed }];
    setMessages(next);
    setInput("");
    setBuying(false);
    setError(null);
    chat.mutate(next, {
      onSuccess: (reply) => setMessages([...next, { role: "assistant", content: reply }]),
      onError: (err) => setError(coachErrorMessage(err)),
    });
  };

  const onSubmit = () => {
    if (buying) send(`¿Puedo comprar esto? ${input.trim()}`);
    else send(input);
  };

  return (
    <KeyboardAvoidingView
      style={styles.root}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      <View style={[styles.body, isWide && pageStyle]}>
        <FlatList
          ref={listRef}
          data={messages}
          keyExtractor={(_, i) => String(i)}
          contentContainerStyle={styles.list}
          onContentSizeChange={() => listRef.current?.scrollToEnd({ animated: true })}
          ListHeaderComponent={
            messages.length === 0 ? (
              <Text style={styles.intro}>
                Preguntame lo que quieras sobre tu plata. Uso tus datos reales de TrackIt
                (se envían a Anthropic en cada consulta).
              </Text>
            ) : null
          }
          renderItem={({ item }) => (
            <View style={[styles.bubble, item.role === "user" ? styles.user : styles.coach]}>
              <Text style={item.role === "user" ? styles.userText : styles.coachText} selectable>
                {item.content}
              </Text>
            </View>
          )}
          ListFooterComponent={
            chat.isPending ? (
              <View style={[styles.bubble, styles.coach, styles.thinking]}>
                <ActivityIndicator size="small" color={colors.primary} />
                <Text style={styles.coachText}>Pensando…</Text>
              </View>
            ) : error ? (
              <Text style={styles.error}>{error}</Text>
            ) : null
          }
        />

        <View style={styles.chips}>
          <Chip label="¿Puedo comprar esto?" active={buying} onPress={() => setBuying(!buying)} />
          <Chip label="Check-in de la quincena" onPress={() => send(CHECK_IN)} />
          <Chip label="¿Me pasé?" onPress={() => send(DID_I_OVERSPEND)} />
        </View>

        <View style={styles.inputRow}>
          <TextInput
            style={styles.input}
            value={input}
            onChangeText={setInput}
            placeholder={buying ? "Qué querés comprar y cuánto cuesta…" : "Escribí tu pregunta…"}
            placeholderTextColor={colors.textSecondary}
            multiline
            onSubmitEditing={onSubmit}
          />
          <Pressable
            onPress={onSubmit}
            disabled={chat.isPending || !input.trim()}
            style={[styles.sendBtn, (chat.isPending || !input.trim()) && styles.sendOff]}
            accessibilityLabel="Enviar"
          >
            <Ionicons name="send" size={18} color="#fff" />
          </Pressable>
        </View>
      </View>
    </KeyboardAvoidingView>
  );
}

function Chip({
  label,
  onPress,
  active,
}: {
  label: string;
  onPress: () => void;
  active?: boolean;
}) {
  return (
    <Pressable onPress={onPress} style={[styles.chip, active && styles.chipActive]}>
      <Text style={[styles.chipText, active && styles.chipTextActive]}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background },
  body: { flex: 1 },
  list: { padding: 16, gap: 10, flexGrow: 1 },
  intro: { color: colors.textSecondary, fontSize: 14, lineHeight: 20, marginBottom: 8 },
  bubble: { maxWidth: "88%", borderRadius: 14, padding: 12 },
  user: { alignSelf: "flex-end", backgroundColor: colors.primary },
  coach: {
    alignSelf: "flex-start",
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  thinking: { flexDirection: "row", gap: 8, alignItems: "center" },
  userText: { color: "#fff", fontSize: 15, lineHeight: 21 },
  coachText: { color: colors.textPrimary, fontSize: 15, lineHeight: 21 },
  error: { color: colors.danger, fontSize: 14, padding: 8 },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: 8, paddingHorizontal: 16, paddingBottom: 8 },
  chip: {
    borderWidth: 1,
    borderColor: colors.primary,
    borderRadius: 999,
    paddingHorizontal: 12,
    paddingVertical: 7,
    backgroundColor: colors.primarySoft,
  },
  chipActive: { backgroundColor: colors.primary },
  chipText: { color: colors.primary, fontSize: 13, fontWeight: "600" },
  chipTextActive: { color: "#fff" },
  inputRow: {
    flexDirection: "row",
    alignItems: "flex-end",
    gap: 8,
    padding: 12,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    backgroundColor: colors.surface,
  },
  input: {
    flex: 1,
    maxHeight: 120,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 12,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 15,
    color: colors.textPrimary,
    backgroundColor: colors.background,
  },
  sendBtn: {
    width: 42,
    height: 42,
    borderRadius: 21,
    backgroundColor: colors.primary,
    alignItems: "center",
    justifyContent: "center",
  },
  sendOff: { opacity: 0.4 },
});
