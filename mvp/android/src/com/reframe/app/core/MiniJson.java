package com.reframe.app.core;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Pure-Java RFC 8259 JSON parser and serializer.
 * Avoids org.json.* so host JVM tests and Android API 26-35 DEX behave identically.
 */
public final class MiniJson {
    private static final int MAX_DEPTH = 64;

    private MiniJson() {
    }

    public static Object parse(String json) {
        if (json == null) {
            throw new IllegalArgumentException("JSON input is null");
        }
        Parser parser = new Parser(json);
        parser.skipWhitespace();
        Object value = parser.parseValue(0);
        parser.skipWhitespace();
        if (!parser.isAtEnd()) {
            throw parser.error("Unexpected trailing character '" + parser.peek() + "'");
        }
        return value;
    }

    @SuppressWarnings("unchecked")
    public static Map<String, Object> parseObject(String json) {
        Object value = parse(json);
        if (!(value instanceof Map)) {
            throw new IllegalArgumentException("Expected JSON object at root");
        }
        return (Map<String, Object>) value;
    }

    public static String stringify(Object value) {
        StringBuilder sb = new StringBuilder();
        writeValue(sb, value);
        return sb.toString();
    }

    public static void writeString(StringBuilder sb, String value) {
        sb.append('"');
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            switch (c) {
                case '"':
                    sb.append("\\\"");
                    break;
                case '\\':
                    sb.append("\\\\");
                    break;
                case '\b':
                    sb.append("\\b");
                    break;
                case '\f':
                    sb.append("\\f");
                    break;
                case '\n':
                    sb.append("\\n");
                    break;
                case '\r':
                    sb.append("\\r");
                    break;
                case '\t':
                    sb.append("\\t");
                    break;
                default:
                    if (c < 0x20) {
                        sb.append(String.format("\\u%04x", (int) c));
                    } else {
                        sb.append(c);
                    }
                    break;
            }
        }
        sb.append('"');
    }

    private static void writeValue(StringBuilder sb, Object value) {
        if (value == null) {
            sb.append("null");
        } else if (value instanceof Boolean) {
            sb.append(((Boolean) value).booleanValue() ? "true" : "false");
        } else if (value instanceof String) {
            writeString(sb, (String) value);
        } else if (value instanceof Number) {
            writeNumber(sb, (Number) value);
        } else if (value instanceof Map) {
            sb.append('{');
            boolean first = true;
            for (Map.Entry<?, ?> entry : ((Map<?, ?>) value).entrySet()) {
                if (!(entry.getKey() instanceof String)) {
                    throw new IllegalArgumentException("JSON object keys must be strings");
                }
                if (!first) {
                    sb.append(',');
                }
                first = false;
                writeString(sb, (String) entry.getKey());
                sb.append(':');
                writeValue(sb, entry.getValue());
            }
            sb.append('}');
        } else if (value instanceof List) {
            sb.append('[');
            List<?> list = (List<?>) value;
            for (int i = 0; i < list.size(); i++) {
                if (i > 0) {
                    sb.append(',');
                }
                writeValue(sb, list.get(i));
            }
            sb.append(']');
        } else {
            throw new IllegalArgumentException("Unsupported JSON value type: " + value.getClass().getName());
        }
    }

    private static void writeNumber(StringBuilder sb, Number number) {
        if (number instanceof Double) {
            double d = number.doubleValue();
            if (Double.isNaN(d) || Double.isInfinite(d)) {
                throw new IllegalArgumentException("Non-finite double is not valid JSON: " + d);
            }
            if (d == 0.0) {
                sb.append("0.0");
            } else {
                sb.append(Double.toString(d));
            }
        } else if (number instanceof Float) {
            float f = number.floatValue();
            if (Float.isNaN(f) || Float.isInfinite(f)) {
                throw new IllegalArgumentException("Non-finite float is not valid JSON: " + f);
            }
            if (f == 0.0f) {
                sb.append("0.0");
            } else {
                sb.append(Float.toString(f));
            }
        } else if (number instanceof Long
                || number instanceof Integer
                || number instanceof Short
                || number instanceof Byte) {
            sb.append(Long.toString(number.longValue()));
        } else {
            sb.append(number.toString());
        }
    }

    private static final class Parser {
        private final String input;
        private int pos;

        Parser(String input) {
            this.input = input;
            this.pos = 0;
        }

        boolean isAtEnd() {
            return pos >= input.length();
        }

        char peek() {
            return input.charAt(pos);
        }

        void skipWhitespace() {
            while (!isAtEnd()) {
                char c = input.charAt(pos);
                if (c == ' ' || c == '\t' || c == '\r' || c == '\n') {
                    pos++;
                } else {
                    break;
                }
            }
        }

        Object parseValue(int depth) {
            if (depth > MAX_DEPTH) {
                throw error("Maximum JSON nesting depth exceeded");
            }
            skipWhitespace();
            if (isAtEnd()) {
                throw error("Unexpected end of JSON input");
            }
            char c = peek();
            switch (c) {
                case '{':
                    return parseObject(depth + 1);
                case '[':
                    return parseArray(depth + 1);
                case '"':
                    return parseString();
                case 't':
                    expectLiteral("true");
                    return Boolean.TRUE;
                case 'f':
                    expectLiteral("false");
                    return Boolean.FALSE;
                case 'n':
                    expectLiteral("null");
                    return null;
                default:
                    if (c == '-' || (c >= '0' && c <= '9')) {
                        return parseNumber();
                    }
                    throw error("Unexpected character '" + c + "'");
            }
        }

        Map<String, Object> parseObject(int depth) {
            expectChar('{');
            Map<String, Object> map = new LinkedHashMap<String, Object>();
            skipWhitespace();
            if (!isAtEnd() && peek() == '}') {
                pos++;
                return map;
            }
            while (true) {
                skipWhitespace();
                if (isAtEnd() || peek() != '"') {
                    throw error("Expected string key in object");
                }
                String key = parseString();
                skipWhitespace();
                expectChar(':');
                Object value = parseValue(depth);
                map.put(key, value);
                skipWhitespace();
                if (isAtEnd()) {
                    throw error("Unterminated JSON object");
                }
                char next = peek();
                if (next == '}') {
                    pos++;
                    return map;
                }
                if (next != ',') {
                    throw error("Expected ',' or '}' in object");
                }
                pos++;
            }
        }

        List<Object> parseArray(int depth) {
            expectChar('[');
            List<Object> list = new ArrayList<Object>();
            skipWhitespace();
            if (!isAtEnd() && peek() == ']') {
                pos++;
                return list;
            }
            while (true) {
                list.add(parseValue(depth));
                skipWhitespace();
                if (isAtEnd()) {
                    throw error("Unterminated JSON array");
                }
                char next = peek();
                if (next == ']') {
                    pos++;
                    return list;
                }
                if (next != ',') {
                    throw error("Expected ',' or ']' in array");
                }
                pos++;
            }
        }

        String parseString() {
            expectChar('"');
            StringBuilder sb = new StringBuilder();
            while (!isAtEnd()) {
                char c = input.charAt(pos++);
                if (c == '"') {
                    return sb.toString();
                }
                if (c < 0x20) {
                    throw error("Unescaped control character in string");
                }
                if (c == '\\') {
                    if (isAtEnd()) {
                        throw error("Unterminated escape sequence");
                    }
                    char esc = input.charAt(pos++);
                    switch (esc) {
                        case '"':
                            sb.append('"');
                            break;
                        case '\\':
                            sb.append('\\');
                            break;
                        case '/':
                            sb.append('/');
                            break;
                        case 'b':
                            sb.append('\b');
                            break;
                        case 'f':
                            sb.append('\f');
                            break;
                        case 'n':
                            sb.append('\n');
                            break;
                        case 'r':
                            sb.append('\r');
                            break;
                        case 't':
                            sb.append('\t');
                            break;
                        case 'u':
                            int code = parseHex4();
                            char ch = (char) code;
                            if (Character.isHighSurrogate(ch)) {
                                if (pos + 6 <= input.length()
                                        && input.charAt(pos) == '\\'
                                        && input.charAt(pos + 1) == 'u') {
                                    int savedPos = pos;
                                    pos += 2;
                                    int lowCode = parseHex4();
                                    char low = (char) lowCode;
                                    if (Character.isLowSurrogate(low)) {
                                        sb.append(ch);
                                        sb.append(low);
                                    } else {
                                        pos = savedPos;
                                        sb.append(ch);
                                    }
                                } else {
                                    sb.append(ch);
                                }
                            } else {
                                sb.append(ch);
                            }
                            break;
                        default:
                            throw error("Invalid escape sequence '\\" + esc + "'");
                    }
                } else {
                    sb.append(c);
                }
            }
            throw error("Unterminated JSON string");
        }

        int parseHex4() {
            if (pos + 4 > input.length()) {
                throw error("Incomplete unicode escape");
            }
            int value = 0;
            for (int i = 0; i < 4; i++) {
                char c = input.charAt(pos++);
                int digit;
                if (c >= '0' && c <= '9') {
                    digit = c - '0';
                } else if (c >= 'a' && c <= 'f') {
                    digit = 10 + (c - 'a');
                } else if (c >= 'A' && c <= 'F') {
                    digit = 10 + (c - 'A');
                } else {
                    throw error("Invalid hex digit '" + c + "' in unicode escape");
                }
                value = (value << 4) | digit;
            }
            return value;
        }

        Number parseNumber() {
            int start = pos;
            if (peek() == '-') {
                pos++;
            }
            if (isAtEnd()) {
                throw error("Invalid number");
            }
            char first = peek();
            if (first == '0') {
                pos++;
            } else if (first >= '1' && first <= '9') {
                while (!isAtEnd() && isDigit(peek())) {
                    pos++;
                }
            } else {
                throw error("Invalid number");
            }
            boolean isFloat = false;
            if (!isAtEnd() && peek() == '.') {
                isFloat = true;
                pos++;
                if (isAtEnd() || !isDigit(peek())) {
                    throw error("Invalid fractional number");
                }
                while (!isAtEnd() && isDigit(peek())) {
                    pos++;
                }
            }
            if (!isAtEnd() && (peek() == 'e' || peek() == 'E')) {
                isFloat = true;
                pos++;
                if (!isAtEnd() && (peek() == '+' || peek() == '-')) {
                    pos++;
                }
                if (isAtEnd() || !isDigit(peek())) {
                    throw error("Invalid exponent in number");
                }
                while (!isAtEnd() && isDigit(peek())) {
                    pos++;
                }
            }
            String token = input.substring(start, pos);
            if (!isFloat) {
                try {
                    return Long.valueOf(Long.parseLong(token));
                } catch (NumberFormatException ignored) {
                    // Fall through to Double for integers exceeding 64-bit signed range.
                }
            }
            try {
                double d = Double.parseDouble(token);
                if (Double.isNaN(d) || Double.isInfinite(d)) {
                    throw error("Number out of range: " + token);
                }
                return Double.valueOf(d);
            } catch (NumberFormatException ex) {
                throw error("Invalid number: " + token);
            }
        }

        boolean isDigit(char c) {
            return c >= '0' && c <= '9';
        }

        void expectChar(char expected) {
            if (isAtEnd() || input.charAt(pos) != expected) {
                throw error("Expected '" + expected + "'");
            }
            pos++;
        }

        void expectLiteral(String literal) {
            if (!input.startsWith(literal, pos)) {
                throw error("Expected literal '" + literal + "'");
            }
            pos += literal.length();
        }

        IllegalArgumentException error(String message) {
            return new IllegalArgumentException(message + " at index " + pos);
        }
    }
}
