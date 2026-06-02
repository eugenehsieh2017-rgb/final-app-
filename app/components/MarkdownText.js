import React from 'react';
import { Text, View, StyleSheet, Platform } from 'react-native';

/**
 * Simple Markdown renderer for React Native.
 * Supports: **bold**, bullet lists (- / * / •), blockquotes (>), and \n newlines.
 * No external dependencies required.
 */
export default function MarkdownText({ text = '', style = {}, textStyle = {} }) {
  if (!text) return null;

  // 1. Normalise literal \n escape sequences that the LLM sometimes sends
  const normalised = text.replace(/\\n/g, '\n');

  // 2. Split into lines
  const lines = normalised.split('\n');

  // 3. Group consecutive blank lines into one blank
  const compacted = [];
  let prevBlank = false;
  for (const line of lines) {
    const isBlank = line.trim() === '';
    if (isBlank && prevBlank) continue; // skip duplicate blanks
    compacted.push(line);
    prevBlank = isBlank;
  }

  // 4. Render each line
  const elements = [];
  let i = 0;
  while (i < compacted.length) {
    const line = compacted[i];
    const trimmed = line.trim();

    // Blank line → small spacer
    if (trimmed === '') {
      elements.push(<View key={`space-${i}`} style={{ height: 6 }} />);
      i++;
      continue;
    }

    // Bullet line: starts with - , * , or •
    if (/^[-*•]\s+/.test(trimmed)) {
      const content = trimmed.replace(/^[-*•]\s+/, '');
      elements.push(
        <View key={`bullet-${i}`} style={styles.bulletRow}>
          <Text style={[styles.bullet, textStyle]}>{'•'}</Text>
          <Text style={[styles.bulletText, textStyle]}>{renderInline(content)}</Text>
        </View>
      );
      i++;
      continue;
    }

    // Numbered list: starts with 1. 2. etc.
    if (/^\d+\.\s+/.test(trimmed)) {
      const match = trimmed.match(/^(\d+)\.\s+(.*)/);
      if (match) {
        elements.push(
          <View key={`num-${i}`} style={styles.bulletRow}>
            <Text style={[styles.bullet, textStyle]}>{match[1]}.</Text>
            <Text style={[styles.bulletText, textStyle]}>{renderInline(match[2])}</Text>
          </View>
        );
        i++;
        continue;
      }
    }

    // Blockquote: starts with >
    if (/^>\s*/.test(trimmed)) {
      const content = trimmed.replace(/^>\s*/, '');
      elements.push(
        <View key={`bq-${i}`} style={styles.blockquote}>
          <Text style={[styles.blockquoteText, textStyle]}>{renderInline(content)}</Text>
        </View>
      );
      i++;
      continue;
    }

    // Heading: starts with # or ##
    if (/^#{1,3}\s+/.test(trimmed)) {
      const level = (trimmed.match(/^(#+)/)?.[1] || '#').length;
      const content = trimmed.replace(/^#{1,3}\s+/, '');
      const headingStyle = level === 1 ? styles.h1 : level === 2 ? styles.h2 : styles.h3;
      elements.push(
        <Text key={`h-${i}`} style={[headingStyle, textStyle]}>
          {renderInline(content)}
        </Text>
      );
      i++;
      continue;
    }

    // Horizontal rule --- or ===
    if (/^[-=]{3,}$/.test(trimmed)) {
      elements.push(<View key={`hr-${i}`} style={styles.hr} />);
      i++;
      continue;
    }

    // Normal paragraph line
    elements.push(
      <Text key={`p-${i}`} style={[styles.paragraph, textStyle]}>
        {renderInline(trimmed)}
      </Text>
    );
    i++;
  }

  return <View style={[styles.container, style]}>{elements}</View>;
}

/**
 * Renders inline markdown within a single line:
 *  **bold** → <Text bold>
 *  *italic* → <Text italic>
 *  `code` → <Text monospace>
 */
function renderInline(text) {
  if (!text) return null;

  // Split by bold, italic, and code patterns
  const parts = [];
  // Pattern matches **bold**, *italic*, `code`
  const regex = /(\*\*(.+?)\*\*|\*(.+?)\*|`(.+?)`)/g;
  let lastIndex = 0;
  let match;

  while ((match = regex.exec(text)) !== null) {
    // Text before this match
    if (match.index > lastIndex) {
      parts.push({ type: 'normal', text: text.slice(lastIndex, match.index) });
    }

    if (match[0].startsWith('**')) {
      parts.push({ type: 'bold', text: match[2] });
    } else if (match[0].startsWith('*')) {
      parts.push({ type: 'italic', text: match[3] });
    } else if (match[0].startsWith('`')) {
      parts.push({ type: 'code', text: match[4] });
    }

    lastIndex = regex.lastIndex;
  }

  // Remaining text after last match
  if (lastIndex < text.length) {
    parts.push({ type: 'normal', text: text.slice(lastIndex) });
  }

  if (parts.length === 0) {
    return text;
  }

  return parts.map((part, idx) => {
    switch (part.type) {
      case 'bold':
        return <Text key={idx} style={styles.bold}>{part.text}</Text>;
      case 'italic':
        return <Text key={idx} style={styles.italic}>{part.text}</Text>;
      case 'code':
        return <Text key={idx} style={styles.code}>{part.text}</Text>;
      default:
        return <Text key={idx}>{part.text}</Text>;
    }
  });
}

const styles = StyleSheet.create({
  container: {
    flexShrink: 1,
  },
  paragraph: {
    color: '#E0E0E0',
    fontSize: 15,
    lineHeight: 23,
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
  },
  bold: {
    fontWeight: '700',
    color: '#FFFFFF',
  },
  italic: {
    fontStyle: 'italic',
    color: '#D0D0D0',
  },
  code: {
    fontFamily: Platform.OS === 'web' ? 'monospace' : 'Courier New',
    backgroundColor: 'rgba(255,255,255,0.08)',
    color: '#10B981',
    paddingHorizontal: 4,
    borderRadius: 4,
    fontSize: 13,
  },
  bulletRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    marginBottom: 4,
  },
  bullet: {
    color: '#10B981',
    fontSize: 15,
    lineHeight: 23,
    marginRight: 8,
    width: 14,
    flexShrink: 0,
  },
  bulletText: {
    flex: 1,
    color: '#E0E0E0',
    fontSize: 15,
    lineHeight: 23,
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
  },
  blockquote: {
    borderLeftWidth: 3,
    borderLeftColor: '#10B981',
    paddingLeft: 12,
    marginVertical: 4,
    backgroundColor: 'rgba(16,185,129,0.06)',
    borderRadius: 4,
    paddingVertical: 4,
  },
  blockquoteText: {
    color: '#B0C4BB',
    fontSize: 14,
    lineHeight: 21,
    fontStyle: 'italic',
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
  },
  h1: {
    color: '#FFFFFF',
    fontSize: 20,
    fontWeight: '700',
    lineHeight: 28,
    marginBottom: 6,
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
  },
  h2: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '700',
    lineHeight: 25,
    marginBottom: 4,
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
  },
  h3: {
    color: '#10B981',
    fontSize: 15,
    fontWeight: '600',
    lineHeight: 23,
    marginBottom: 2,
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
  },
  hr: {
    height: 1,
    backgroundColor: 'rgba(255,255,255,0.1)',
    marginVertical: 10,
  },
});
