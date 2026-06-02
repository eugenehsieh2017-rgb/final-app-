import React, { useState, useEffect, useRef } from 'react';
import { View, Text, StyleSheet, ScrollView, TouchableOpacity, Animated, Platform, TextInput } from 'react-native';
import { theme } from '../theme';
import ScoreCard from './ScoreCard';
import TimelineProgress from './TimelineProgress';
import ChartCard from './ChartCard';
import MarkdownText from './MarkdownText';

export default function AssistantChat({ isOpen, onToggle, externalQuery, spatialContext }) {
  const [messages, setMessages] = useState([]);
  const [inputText, setInputText] = useState('');
  const [isProcessing, setIsProcessing] = useState(false);
  const [scenarios, setScenarios] = useState([]);
  const [activeScenario, setActiveScenario] = useState(null);
  const heightAnim = useRef(new Animated.Value(450)).current;
  const scrollViewRef = useRef();

  useEffect(() => {
    // Fetch scenarios
    fetch('http://10.131.128.192:8000/api/analysis/scenarios')
      .then(res => res.json())
      .then(data => {
        if (data.status === 'success') {
          setScenarios(data.scenarios);
        }
      })
      .catch(e => console.error('Failed to fetch scenarios', e));
  }, []);

  useEffect(() => {
    if (externalQuery) {
      setInputText(externalQuery);
      if (!isOpen && onToggle) onToggle();
    }
  }, [externalQuery]);

  useEffect(() => {
    const toValue = isOpen ? 450 : 0;
    Animated.spring(heightAnim, {
      toValue,
      useNativeDriver: false,
      friction: 8,
      tension: 50
    }).start();
  }, [isOpen]);

  const sendMessage = async () => {
    if (!inputText.trim()) return;

    // Add user message to UI
    setMessages(prev => [...prev, { id: Date.now().toString(), type: 'user', text: inputText }]);

    let finalQuery = inputText;

    // Inject active scenario instructions if selected
    if (activeScenario) {
      finalQuery = `[套用情境: ${activeScenario.name}]\n請依以下報告結構回應\n${activeScenario.report_structure.join(', ')}\n\n使用者指令：${inputText}`;
    }

    if (spatialContext) {
      finalQuery += `\n[系統附加空間數據]: ${spatialContext.text}\nGeoJSON: ${JSON.stringify(spatialContext.geojson)}`;
    }

    setInputText('');
    setIsProcessing(true);

    const currentTimeline = [];

    try {
      if (Platform.OS === 'web') {
        // Use SSE for web
        const eventSource = new EventSource(`http://10.131.128.192:8000/api/chat/stream?q=${encodeURIComponent(finalQuery)}`);
        let streamCompleted = false;

        eventSource.onmessage = (event) => {
          try {
            const data = JSON.parse(event.data);

            if (data.type === 'score_card') {
              setMessages(prev => [...prev, {
                type: 'score',
                title: data.title,
                score: data.score,
                details: [`總面積：${data.area_sqm} m²`, `分區：${data.zone}`]
              }]);
              streamCompleted = true;
              eventSource.close();
              setIsProcessing(false);
            } else if (data.type === 'stream_done') {
              streamCompleted = true;
              eventSource.close();
              setIsProcessing(false);
            } else if (data.chunk) {
              setMessages(prev => {
                const lastMsg = prev[prev.length - 1];
                if (lastMsg && lastMsg.type === 'system_stream') {
                  return [...prev.slice(0, -1), { ...lastMsg, text: lastMsg.text + data.chunk }];
                } else {
                  return [...prev, { type: 'system_stream', text: data.chunk }];
                }
              });
            } else if (data.step) {
              const existingStepIdx = currentTimeline.findIndex(s => s.text === data.step);
              if (existingStepIdx >= 0) {
                currentTimeline[existingStepIdx].status = data.status === 'completed' ? 'done' : 'loading';
              } else {
                currentTimeline.push({
                  text: data.step,
                  status: data.status === 'completed' ? 'done' : 'loading',
                  time: data.time
                });
              }
              setMessages(prev => {
                const filtered = prev.filter(p => p.type !== 'timeline');
                return [...filtered, { type: 'timeline', steps: [...currentTimeline] }];
              });
            }
          } catch (e) {
            console.error('Error parsing SSE event:', e);
          }
        };

        eventSource.onerror = (e) => {
          eventSource.close();
          if (streamCompleted) {
            setIsProcessing(false);
            return;
          }
          console.error('SSE EventSource Error:', e);
          setMessages(prev => [...prev, { type: 'system', text: '系統提示：伺服器連線失敗' }]);
          setIsProcessing(false);
        };

      } else {
        // Fallback for native devices: plain fetch + manual SSE line parsing
        // AbortController gives us a 30-second timeout so the spinner never hangs forever
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 30000);

        try {
          const response = await fetch(
            `http://10.131.128.192:8000/api/chat/stream?q=${encodeURIComponent(finalQuery)}`,
            { signal: controller.signal }
          );
          clearTimeout(timeoutId);
          const rawText = await response.text();

          // SSE format: each event is "data: <json>\n\n"
          // Split into lines and process each one
          const lines = rawText.split('\n');
          let fullChunk = '';

          for (const line of lines) {
            const trimmed = line.trim();
            if (!trimmed.startsWith('data:')) continue;

            // Step 1: Remove the "data: " prefix
            const jsonStr = trimmed.replace(/^data:\s*/, '');
            if (!jsonStr || jsonStr === '[DONE]') continue;

            // Step 2: Parse JSON
            let data;
            try {
              data = JSON.parse(jsonStr);
            } catch (e) {
              continue; // skip malformed lines
            }

            // Step 3 & 4: Extract fields and update state
            if (data.type === 'score_card') {
              setMessages(prev => [...prev, {
                type: 'score',
                title: data.title,
                score: data.score,
                details: [`總面積：${data.area_sqm} m²`, `分區：${data.zone}`]
              }]);
            } else if (data.type === 'stream_done') {
              break;
            } else if (data.chunk) {
              fullChunk += data.chunk;
            } else if (data.step) {
              const existingStepIdx = currentTimeline.findIndex(s => s.text === data.step);
              if (existingStepIdx >= 0) {
                currentTimeline[existingStepIdx].status = data.status === 'completed' ? 'done' : 'loading';
              } else {
                currentTimeline.push({
                  text: data.step,
                  status: data.status === 'completed' ? 'done' : 'loading',
                  time: data.time
                });
              }
              setMessages(prev => {
                const filtered = prev.filter(p => p.type !== 'timeline');
                return [...filtered, { type: 'timeline', steps: [...currentTimeline] }];
              });
            }
          }

          // Push the accumulated AI reply as one bubble
          if (fullChunk) {
            setMessages(prev => [...prev, { type: 'system_stream', text: fullChunk }]);
          } else if (currentTimeline.length === 0) {
            // Got a response but nothing to show — show a friendly message
            setMessages(prev => [...prev, { type: 'system', text: '（伺服器未返回任何內容，請再試一次）' }]);
          }
        } catch (error) {
          clearTimeout(timeoutId);
          if (error.name === 'AbortError') {
            setMessages(prev => [...prev, { type: 'system', text: '系統提示：請求逾時（30秒），請確認後端是否正常運行後重試。' }]);
          } else {
            setMessages(prev => [...prev, { type: 'system', text: `系統提示：連線失敗 (${error.message})` }]);
          }
        } finally {
          setIsProcessing(false);
        }
      }

    } catch (error) {
      console.error('Error starting chat stream:', error);
      setMessages(prev => [...prev, { type: 'system', text: `系統提示：發生錯誤 (${error.message})` }]);
      setIsProcessing(false);
    }
  };

  useEffect(() => {
    if (isOpen && messages.length === 0) {
      setMessages([{ type: 'system', text: '您好！我是 TerraMind 空間智能助手，請告訴我您想分析哪一塊地，或是您需要什麼地政法規資訊？' }]);
    }
  }, [isOpen]);

  return (
    <Animated.View style={[styles.container, { height: heightAnim, opacity: heightAnim.interpolate({inputRange:[0, 400], outputRange:[0, 1]}) }]}>
      {/* Draggable Handle Area - acts as a close/open toggle */}
      <TouchableOpacity
        style={styles.handleContainer}
        onPress={onToggle}
        activeOpacity={0.7}
      >
        <View style={styles.handle} />
      </TouchableOpacity>

      {/* Scenarios Selector (Pills) */}
      {scenarios.length > 0 && (
        <View style={styles.scenariosContainer}>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.scenariosScroll}>
            {scenarios.map((s) => (
              <TouchableOpacity
                key={s.id}
                style={[styles.scenarioPill, activeScenario?.id === s.id && styles.scenarioPillActive]}
                onPress={() => setActiveScenario(activeScenario?.id === s.id ? null : s)}
                activeOpacity={0.7}
              >
                <Text style={[styles.scenarioPillText, activeScenario?.id === s.id && styles.scenarioPillTextActive]}>
                  {s.icon || '📋'} {s.name}
                </Text>
              </TouchableOpacity>
            ))}
          </ScrollView>
        </View>
      )}

      <ScrollView ref={scrollViewRef} style={styles.scrollArea} contentContainerStyle={{ paddingBottom: 20 }}>
        {messages.map((msg, index) => (
          <View key={index} style={[
            styles.messageWrapper,
            msg.type === 'user' ? styles.messageUserWrapper : styles.messageSystemWrapper
          ]}>
            <View style={[
              styles.messageBubble,
              msg.type === 'user' ? styles.messageBubbleUser : styles.messageBubbleSystem,
              msg.type === 'approval' && styles.approvalCard,
              (msg.type === 'timeline' || msg.type === 'score' || msg.type === 'chart') && { backgroundColor: 'transparent', borderWidth: 0, padding: 0 }
            ]}>
              {msg.type === 'timeline' ? (
                <TimelineProgress steps={msg.steps} />
              ) : msg.type === 'score' ? (
                <ScoreCard title={msg.title} score={msg.score} details={msg.details} />
              ) : msg.type === 'chart' ? (
                <ChartCard title={msg.title} />
              ) : msg.type === 'user' ? (
                <Text style={[styles.messageText, styles.textUser]}>{msg.text}</Text>
              ) : (
                <MarkdownText text={msg.text} textStyle={styles.textSystem} />
              )}

              {msg.type === 'approval' && (
                <View style={styles.actionRow}>
                  <TouchableOpacity activeOpacity={0.7} style={styles.buttonPrimary}>
                    <Text style={styles.buttonTextPrimary}>確認執行</Text>
                  </TouchableOpacity>
                  <TouchableOpacity activeOpacity={0.7} style={styles.buttonSecondary}>
                    <Text style={styles.buttonTextSecondary}>取消</Text>
                  </TouchableOpacity>
                </View>
              )}
            </View>
          </View>
        ))}
        {isProcessing && (
          <View style={styles.loadingContainer}>
            <View style={styles.glowIndicator} />
            <Text style={styles.loadingText}>TerraMind 分析中...</Text>
          </View>
        )}
      </ScrollView>

      {/* Input Bar */}
      <View style={styles.inputContainer}>
        <TextInput
          style={styles.textInput}
          placeholder="詢問 TerraMind..."
          placeholderTextColor="#666"
          value={inputText}
          onChangeText={setInputText}
          onSubmitEditing={sendMessage}
          returnKeyType="send"
          editable={!isProcessing}
        />
        <TouchableOpacity
          style={[styles.sendButton, (isProcessing || !inputText.trim()) && { opacity: 0.5 }]}
          onPress={sendMessage}
          disabled={isProcessing || !inputText.trim()}
        >
          <Text style={styles.sendButtonText}>Send</Text>
        </TouchableOpacity>
      </View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  container: {
    borderTopLeftRadius: 32,
    borderTopRightRadius: 32,
    position: 'absolute',
    bottom: 0,
    width: '100%',
    zIndex: 50,
    overflow: 'hidden',
    ...(Platform.OS === 'web' ? {
      ...theme.glass,
      boxShadow: '0 -20px 50px rgba(0, 0, 0, 0.6)'
    } : { backgroundColor: 'rgba(30,30,30,0.95)' }),
  },
  handleContainer: {
    width: '100%',
    paddingVertical: 16,
    alignItems: 'center',
    backgroundColor: 'transparent',
    borderBottomWidth: 1,
    borderColor: 'transparent',
    zIndex: 10,
  },
  handle: {
    width: 48,
    height: 5,
    borderRadius: 3,
    backgroundColor: 'rgba(255,255,255,0.3)',
  },
  scrollArea: {
    flex: 1,
    paddingHorizontal: 24,
    paddingTop: 10,
  },
  scenariosContainer: {
    borderBottomWidth: 1,
    borderColor: 'rgba(255,255,255,0.05)',
    paddingBottom: 10,
    marginBottom: 10,
  },
  scenariosScroll: {
    paddingHorizontal: 24,
    gap: 8,
  },
  scenarioPill: {
    backgroundColor: 'rgba(255,255,255,0.05)',
    paddingHorizontal: 16,
    paddingVertical: 8,
    borderRadius: 100,
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.1)',
    marginRight: 8,
  },
  scenarioPillActive: {
    backgroundColor: 'rgba(16, 185, 129, 0.15)',
    borderColor: 'rgba(16, 185, 129, 0.4)',
  },
  scenarioPillText: {
    color: '#A0A0A0',
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    fontSize: 14,
    fontWeight: '500',
  },
  scenarioPillTextActive: {
    color: '#10B981',
    fontWeight: '600',
  },
  messageWrapper: {
    width: '100%',
    marginBottom: 20,
    flexDirection: 'row',
  },
  messageUserWrapper: {
    justifyContent: 'flex-end',
  },
  messageSystemWrapper: {
    justifyContent: 'flex-start',
  },
  messageBubble: {
    maxWidth: '90%',
    padding: 16,
    borderRadius: 20,
  },
  messageBubbleUser: {
    backgroundColor: 'rgba(16, 185, 129, 0.15)',
    borderWidth: 1,
    borderColor: 'rgba(16, 185, 129, 0.3)',
    borderBottomRightRadius: 4,
  },
  messageBubbleSystem: {
    backgroundColor: 'transparent',
    padding: 0,
    maxWidth: '95%',
  },
  approvalCard: {
    width: '95%',
    maxWidth: '100%',
    borderWidth: 1,
    borderColor: 'rgba(16, 185, 129, 0.3)',
    backgroundColor: 'rgba(16, 185, 129, 0.05)',
    padding: 16,
    borderRadius: 16,
  },
  messageText: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    fontSize: 16,
    lineHeight: 24,
  },
  textUser: {
    color: '#FFFFFF',
    fontWeight: '500',
  },
  textSystem: {
    color: '#E0E0E0',
    fontWeight: '400',
  },
  actionRow: {
    flexDirection: 'row',
    marginTop: 16,
    justifyContent: 'flex-start',
    gap: 12,
  },
  buttonPrimary: {
    backgroundColor: theme.colors.primary,
    paddingVertical: 10,
    paddingHorizontal: 20,
    borderRadius: 100,
    alignItems: 'center',
  },
  buttonSecondary: {
    backgroundColor: 'rgba(255,255,255,0.05)',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.1)',
    paddingVertical: 10,
    paddingHorizontal: 20,
    borderRadius: 100,
    alignItems: 'center',
  },
  buttonTextPrimary: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    color: '#ffffff',
    fontWeight: '600',
    fontSize: 14,
  },
  buttonTextSecondary: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    color: '#A0A0A0',
    fontWeight: '600',
    fontSize: 14,
  },
  loadingContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    padding: 10,
    marginTop: -10,
  },
  glowIndicator: {
    width: 12,
    height: 12,
    borderRadius: 6,
    backgroundColor: theme.colors.primary,
    shadowColor: theme.colors.primary,
    shadowOffset: { width: 0, height: 0 },
    shadowOpacity: 0.8,
    shadowRadius: 10,
  },
  loadingText: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    color: '#A0A0A0',
    marginLeft: 12,
    fontSize: 14,
    fontWeight: '500',
  },
  inputContainer: {
    flexDirection: 'row',
    paddingHorizontal: 20,
    paddingVertical: 12,
    borderTopWidth: 1,
    borderColor: 'rgba(255,255,255,0.05)',
    alignItems: 'center',
    marginBottom: 10,
  },
  textInput: {
    flex: 1,
    backgroundColor: 'rgba(255,255,255,0.05)',
    color: '#fff',
    borderRadius: 20,
    paddingHorizontal: 16,
    paddingVertical: 10,
    fontSize: 15,
    marginRight: 10,
  },
  sendButton: {
    backgroundColor: theme.colors.primary,
    borderRadius: 20,
    paddingHorizontal: 16,
    paddingVertical: 10,
  },
  sendButtonText: {
    color: '#fff',
    fontWeight: '600',
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
  },
});
