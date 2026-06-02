import React, { useState, useEffect, useRef } from 'react';
import { StyleSheet, View, SafeAreaView, Platform, Text, TouchableOpacity, TextInput, ScrollView, Alert } from 'react-native';
import TerraMap from './components/TerraMap';
import AssistantChat from './components/AssistantChat';
import SignIn from './screens/SignIn';
import DataCenterModal from './components/DataCenterModal';
import { theme } from './theme';

// SVG icons as inline strings rendered via <img> on web
const SvgIcon = ({ svg, size = 24 }) => {
  if (Platform.OS !== 'web') return null;
  const encoded = btoa(unescape(encodeURIComponent(svg)));
  return (
    <img
      src={`data:image/svg+xml;base64,${encoded}`}
      width={size}
      height={size}
      style={{ display: 'block' }}
    />
  );
};

const SVG = {
  search: (c='#fff') => `<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="${c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>`,
  draw:   (c='#fff') => `<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="${c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>`,
  layers: (c='#fff') => `<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="${c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 12 12 17 22 12"/><polyline points="2 17 12 22 22 17"/></svg>`,
  spark:  (c='#10B981') => `<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="${c}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="m12 3-1.912 5.813a2 2 0 0 1-1.275 1.275L3 12l5.813 1.912a2 2 0 0 1 1.275 1.275L12 21l1.912-5.813a2 2 0 0 1 1.275-1.275L21 12l-5.813-1.912a2 2 0 0 1-1.275-1.275L12 3Z"/></svg>`,
  trash:  (c='#ef4444') => `<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="${c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><line x1="10" y1="11" x2="10" y2="17"/><line x1="14" y1="11" x2="14" y2="17"/></svg>`,
  folder: (c='#9CA3AF') => `<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="${c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.93a2 2 0 0 1-1.66-.9l-1.22-1.8A2 2 0 0 0 7.53 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/></svg>`,
  user:   (c='#9CA3AF') => `<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="${c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>`,
};

// Inject global CSS once for web micro-interactions
let cssInjected = false;
function injectCSS() {
  if (cssInjected || Platform.OS !== 'web') return;
  cssInjected = true;
  const style = document.createElement('style');
  style.innerHTML = `
    .tm-glass {
      background: rgba(14, 18, 24, 0.72) !important;
      backdrop-filter: blur(28px) saturate(180%) !important;
      -webkit-backdrop-filter: blur(28px) saturate(180%) !important;
      border: 1px solid rgba(255,255,255,0.14) !important;
      box-shadow: 0 12px 48px rgba(0,0,0,0.60), inset 0 1px 0 rgba(255,255,255,0.07) !important;
    }
    .tm-btn { transition: transform 0.17s cubic-bezier(0.25,1,0.5,1) !important; cursor: pointer !important; }
    .tm-btn:active { transform: scale(0.90) !important; }
    .tm-tab { transition: background 0.25s cubic-bezier(0.25,1,0.5,1), transform 0.17s cubic-bezier(0.25,1,0.5,1) !important; cursor: pointer !important; }
    .tm-tab:active { transform: scale(0.93) !important; }
    .tm-tab-active { background: rgba(16,185,129,0.18) !important; }
  `;
  document.head.appendChild(style);
}

export default function App() {
  const [isLoggedIn, setIsLoggedIn] = useState(false);
  const [isAssistantOpen, setIsAssistantOpen] = useState(true);
  const [activeTab, setActiveTab] = useState('assistant');
  const [externalQuery, setExternalQuery] = useState('');
  const [spatialContext, setSpatialContext] = useState(null);
  const [isDataCenterOpen, setIsDataCenterOpen] = useState(false);
  const [uploadTimestamp, setUploadTimestamp] = useState(Date.now());
  const [searchQuery, setSearchQuery] = useState('');
  const mapRef = useRef(null);

  // Projects State
  const [projects, setProjects] = useState([
    { id: 1, title: '台中市西屯區 建地評估', date: '2026-05-27', tags: ['法規檢索', '影像辨識'] },
    { id: 2, title: '七期 容積率評估', date: '2026-05-25', tags: ['PostGIS', '空間分析'] }
  ]);
  const [editingProjectId, setEditingProjectId] = useState(null);
  const [editTitle, setEditTitle] = useState('');

  const addProject = () => {
    const newProj = {
      id: Date.now(),
      title: '新增專案',
      date: new Date().toISOString().split('T')[0],
      tags: ['新專案']
    };
    setProjects([newProj, ...projects]);
  };

  const deleteProject = (id) => {
    setProjects(projects.filter(p => p.id !== id));
  };

  const startEditingProject = (id, title) => {
    setEditingProjectId(id);
    setEditTitle(title);
  };

  const saveProjectTitle = (id) => {
    setProjects(projects.map(p => p.id === id ? { ...p, title: editTitle } : p));
    setEditingProjectId(null);
  };

  const mockGeoJson = [
    {
      color: theme.colors.primary,
      data: { type:'Feature', geometry:{ type:'Polygon', coordinates:[[[120.671,24.145],[120.675,24.145],[120.675,24.149],[120.671,24.149],[120.671,24.145]]] } }
    }
  ];

  const handleSearch = async () => {
    if (!searchQuery.trim()) return;
    try {
      const res = await fetch(`https://nominatim.openstreetmap.org/search?format=json&q=${encodeURIComponent(searchQuery)}`);
      const data = await res.json();
      if (data && data.length > 0) {
        const { lat, lon } = data[0];
        if (mapRef.current) {
          mapRef.current.flyTo(parseFloat(lat), parseFloat(lon), 16);
        }
      } else {
        Alert.alert('找不到地點', '請嘗試其他關鍵字');
      }
    } catch (e) {
      console.error('Search error:', e);
    }
  };

  useEffect(() => {
    if (Platform.OS === 'web') {
      const link = document.createElement('link');
      link.href = 'https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700&display=swap';
      link.rel = 'stylesheet';
      document.head.appendChild(link);
      injectCSS();
    }
  }, []);

  if (!isLoggedIn) {
    return (
      <View style={styles.webWrapper}>
        <SignIn onLogin={() => setIsLoggedIn(true)} />
      </View>
    );
  }

  const handleTabPress = (tab) => {
    setActiveTab(tab);
    if (tab === 'assistant') setIsAssistantOpen(true);
  };

  const handlePolygonDrawn = async (geojson) => {
    try {
      const res = await fetch('http://10.131.128.192:8000/api/analysis/calculate_area', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ geojson })
      });
      const result = await res.json();

      let areaText = '';
      if (result.status === 'success') {
        areaText = `面積：${result.area_sqm} 平方公尺`;
      }

      setSpatialContext({
        text: areaText,
        geojson: geojson
      });

      setExternalQuery('已選定地塊，請問您想進行什麼分析？');
    } catch (e) {
      console.error(e);
      setSpatialContext({ text: '面積計算失敗', geojson });
      setExternalQuery('已選定地塊，請問您想進行什麼分析？');
    }
  };

  return (
    <View style={styles.webWrapper}>
      <SafeAreaView style={styles.container}>

        {/* MAP LAYER */}
        <View style={styles.mapContainer}>
          <TerraMap ref={mapRef} geojsonLayers={mockGeoJson} onPolygonDrawn={handlePolygonDrawn} uploadTimestamp={uploadTimestamp} />

          {/* Search Pill */}
          <View
            style={styles.searchPill}
            className={Platform.OS === 'web' ? 'tm-glass' : undefined}
          >
            <TextInput
              style={styles.searchText}
              placeholder="搜尋地點或地號..."
              placeholderTextColor="#9CA3AF"
              value={searchQuery}
              onChangeText={setSearchQuery}
              onSubmitEditing={handleSearch}
              returnKeyType="search"
            />
            <TouchableOpacity
              activeOpacity={0.7}
              style={styles.iconBtnSearch}
              className={Platform.OS === 'web' ? 'tm-btn' : undefined}
              onPress={handleSearch}
            >
              <SvgIcon svg={SVG.search()} size={20} />
              {Platform.OS !== 'web' && <Text style={{color:'#fff',fontSize:18}}>🔍</Text>}
            </TouchableOpacity>
          </View>

          {/* Tool Stack */}
          <View
            style={styles.toolStack}
            className={Platform.OS === 'web' ? 'tm-glass' : undefined}
          >
            <TouchableOpacity
              activeOpacity={0.7}
              style={styles.toolBtn}
              className={Platform.OS === 'web' ? 'tm-btn' : undefined}
              onPress={() => mapRef.current?.startDrawing()}
            >
              <SvgIcon svg={SVG.draw()} size={22} />
              {Platform.OS !== 'web' && <Text style={{color:'#fff',fontSize:18}}>✏️</Text>}
            </TouchableOpacity>
            <View style={styles.toolDivider} />
            <TouchableOpacity
              activeOpacity={0.7}
              style={styles.toolBtn}
              className={Platform.OS === 'web' ? 'tm-btn' : undefined}
              onPress={() => setIsDataCenterOpen(true)}
            >
              <SvgIcon svg={SVG.layers()} size={22} />
              {Platform.OS !== 'web' && <Text style={{color:'#fff',fontSize:18}}>🗂️</Text>}
            </TouchableOpacity>
            <View style={styles.toolDivider} />
            <TouchableOpacity
              activeOpacity={0.7}
              style={styles.toolBtn}
              className={Platform.OS === 'web' ? 'tm-btn' : undefined}
              onPress={() => {
                mapRef.current?.clearDrawing?.();
                setSpatialContext(null);
              }}
            >
              <SvgIcon svg={SVG.trash()} size={20} />
              {Platform.OS !== 'web' && <Text style={{color:'#ef4444',fontSize:18}}>🗑️</Text>}
            </TouchableOpacity>
          </View>
        </View>

        {/* DATA CENTER MODAL */}
        <DataCenterModal
          visible={isDataCenterOpen}
          onClose={() => setIsDataCenterOpen(false)}
          onUploadSuccess={() => setUploadTimestamp(Date.now())}
        />

        {/* CHAT PANEL */}
        <AssistantChat
          isOpen={isAssistantOpen}
          onToggle={() => setIsAssistantOpen(!isAssistantOpen)}
          externalQuery={externalQuery}
          spatialContext={spatialContext}
        />

        {/* FLOATING DOCK (only when assistant is closed) */}
        {!isAssistantOpen && (
          <View style={styles.dockContainer}>
            <View
              style={styles.dock}
              className={Platform.OS === 'web' ? 'tm-glass' : undefined}
            >
              {/* Assistant tab */}
              <TouchableOpacity
                activeOpacity={0.85}
                className={Platform.OS === 'web'
                  ? `tm-tab${activeTab === 'assistant' ? ' tm-tab-active' : ''}`
                  : undefined}
                style={[styles.tabItem, activeTab === 'assistant' && styles.tabItemActive]}
                onPress={() => handleTabPress('assistant')}
              >
                <SvgIcon
                  svg={SVG.spark(activeTab === 'assistant' ? '#10B981' : '#555')}
                  size={22}
                />
                {Platform.OS !== 'web' && <Text style={{color:'#10B981',fontSize:20}}>✨</Text>}
                <Text style={[styles.tabLabel, activeTab === 'assistant' && styles.tabLabelActive]}>
                  Assistant
                </Text>
              </TouchableOpacity>

              {/* Projects tab */}
              <TouchableOpacity
                activeOpacity={0.85}
                className={Platform.OS === 'web'
                  ? `tm-tab${activeTab === 'projects' ? ' tm-tab-active' : ''}`
                  : undefined}
                style={[styles.tabItem, activeTab === 'projects' && styles.tabItemActive]}
                onPress={() => handleTabPress('projects')}
              >
                <SvgIcon svg={SVG.folder(activeTab === 'projects' ? '#10B981' : '#9CA3AF')} size={22} />
                {Platform.OS !== 'web' && <Text style={{color:'#888',fontSize:20}}>📁</Text>}
                <Text style={[styles.tabLabel, activeTab === 'projects' && styles.tabLabelActive]}>
                  Projects
                </Text>
              </TouchableOpacity>

              {/* Profile tab */}
              <TouchableOpacity
                activeOpacity={0.85}
                className={Platform.OS === 'web'
                  ? `tm-tab${activeTab === 'profile' ? ' tm-tab-active' : ''}`
                  : undefined}
                style={[styles.tabItem, activeTab === 'profile' && styles.tabItemActive]}
                onPress={() => handleTabPress('profile')}
              >
                <SvgIcon svg={SVG.user(activeTab === 'profile' ? '#10B981' : '#9CA3AF')} size={22} />
                {Platform.OS !== 'web' && <Text style={{color:'#888',fontSize:20}}>👤</Text>}
                <Text style={[styles.tabLabel, activeTab === 'profile' && styles.tabLabelActive]}>
                  Profile
                </Text>
              </TouchableOpacity>
            </View>
          </View>
        )}

        {/* PROJECTS OVERLAY */}
        {activeTab === 'projects' && !isAssistantOpen && (
          <View style={[styles.overlayPanel, Platform.OS === 'web' ? { ...theme.glass } : { backgroundColor: 'rgba(30,30,30,0.95)' }]}>
            <View style={styles.overlayHeader}>
              <Text style={styles.overlayTitle}>📁 我的專案</Text>
              <View style={{flexDirection: 'row', alignItems: 'center', gap: 16}}>
                <TouchableOpacity onPress={addProject} style={{paddingHorizontal: 8}}>
                  <Text style={{color: '#10B981', fontSize: 24, fontWeight: 'bold'}}>+</Text>
                </TouchableOpacity>
                <TouchableOpacity onPress={() => setActiveTab('assistant')}>
                  <Text style={{color: '#888', fontSize: 20}}>✕</Text>
                </TouchableOpacity>
              </View>
            </View>
            <ScrollView style={{maxHeight: 400}}>
            {projects.map(proj => (
              <View key={proj.id} style={styles.projectCard}>
                <View style={{flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start'}}>
                  {editingProjectId === proj.id ? (
                    <TextInput
                      style={{flex: 1, color: '#fff', fontSize: 16, borderBottomWidth: 1, borderBottomColor: '#10B981', padding: 0}}
                      value={editTitle}
                      onChangeText={setEditTitle}
                      onBlur={() => saveProjectTitle(proj.id)}
                      onSubmitEditing={() => saveProjectTitle(proj.id)}
                      autoFocus
                    />
                  ) : (
                    <Text style={{flex: 1, ...styles.projectTitle}} numberOfLines={1}>{proj.title}</Text>
                  )}
                  <View style={{flexDirection: 'row'}}>
                    {editingProjectId !== proj.id && (
                      <TouchableOpacity onPress={() => startEditingProject(proj.id, proj.title)} style={{padding: 4, marginLeft: 10}}>
                        <SvgIcon svg={SVG.draw('#888')} size={18} />
                        {Platform.OS !== 'web' && <Text style={{color:'#888'}}>✏️</Text>}
                      </TouchableOpacity>
                    )}
                    <TouchableOpacity onPress={() => deleteProject(proj.id)} style={{padding: 4, marginLeft: 10}}>
                      <SvgIcon svg={SVG.trash('#ef4444')} size={18} />
                      {Platform.OS !== 'web' && <Text style={{color:'#ef4444'}}>🗑️</Text>}
                    </TouchableOpacity>
                  </View>
                </View>
                <Text style={styles.projectDate}>{proj.date}</Text>
                <View style={styles.projectTags}>
                  {proj.tags.map((tag, idx) => (
                    <Text key={idx} style={styles.projectTag}>{tag}</Text>
                  ))}
                </View>
              </View>
            ))}
            </ScrollView>
          </View>
        )}

        {/* PROFILE OVERLAY */}
        {activeTab === 'profile' && !isAssistantOpen && (
          <View style={[styles.overlayPanel, Platform.OS === 'web' ? { ...theme.glass } : { backgroundColor: 'rgba(30,30,30,0.95)' }]}>
            <View style={styles.overlayHeader}>
              <Text style={styles.overlayTitle}>👤 個人資料</Text>
              <TouchableOpacity onPress={() => setActiveTab('assistant')}>
                <Text style={{color: '#888', fontSize: 20}}>✕</Text>
              </TouchableOpacity>
            </View>
            <View style={{ alignItems: 'center', marginVertical: 20 }}>
              <View style={{ width: 80, height: 80, borderRadius: 40, backgroundColor: 'rgba(16,185,129,0.2)', justifyContent: 'center', alignItems: 'center', marginBottom: 16 }}>
                <Text style={{ fontSize: 32 }}>👨‍💼</Text>
              </View>
              <Text style={{ color: '#fff', fontSize: 18, fontWeight: 'bold' }}>管理員</Text>
              <Text style={{ color: '#888', fontSize: 14, marginTop: 4 }}>admin@terramind.ai</Text>
            </View>
            <TouchableOpacity style={{ backgroundColor: 'rgba(239, 68, 68, 0.1)', padding: 12, borderRadius: 12, alignItems: 'center', marginTop: 20 }} onPress={() => setIsLoggedIn(false)}>
              <Text style={{ color: '#EF4444', fontWeight: 'bold' }}>登出</Text>
            </TouchableOpacity>
          </View>
        )}

      </SafeAreaView>
    </View>
  );
}

const styles = StyleSheet.create({
  webWrapper: {
    flex: 1,
    backgroundColor: '#050505',
    alignItems: 'center',
  },
  container: {
    flex: 1,
    width: '100%',
    maxWidth: Platform.OS === 'web' ? 450 : '100%',
    backgroundColor: '#000',
    position: 'relative',
    overflow: 'hidden',
  },
  mapContainer: {
    flex: 1,
    width: '100%',
    position: 'relative',
  },

  /* Search Pill */
  searchPill: {
    position: 'absolute',
    top: Platform.OS === 'ios' ? 60 : 40,
    alignSelf: 'center',
    width: '85%',
    height: 48,
    flexDirection: 'row',
    alignItems: 'center',
    paddingLeft: 20,
    paddingRight: 6,
    borderRadius: 100,
    zIndex: 10,
    backgroundColor: 'rgba(14,18,24,0.90)',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.14)',
  },
  searchText: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    color: '#9CA3AF',
    fontSize: 15,
    flex: 1,
    fontWeight: '400',
  },
  iconBtnSearch: {
    width: 36, height: 36,
    borderRadius: 18,
    justifyContent: 'center',
    alignItems: 'center',
    backgroundColor: 'transparent',
  },

  /* Tool Stack */
  toolStack: {
    position: 'absolute',
    right: 24,
    top: 116,
    borderRadius: 20,
    paddingVertical: 6,
    zIndex: 10,
    alignItems: 'center',
    backgroundColor: 'rgba(14,18,24,0.90)',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.14)',
  },
  toolBtn: {
    width: 44, height: 44,
    justifyContent: 'center',
    alignItems: 'center',
  },
  toolDivider: {
    width: 24, height: 1,
    backgroundColor: 'rgba(255,255,255,0.12)',
    marginVertical: 2,
  },

  /* Floating Dock */
  dockContainer: {
    position: 'absolute',
    bottom: 24,
    width: '100%',
    alignItems: 'center',
    zIndex: 30,
  },
  dock: {
    flexDirection: 'row',
    paddingVertical: 6,
    paddingHorizontal: 6,
    borderRadius: 100,
    width: '85%',
    backgroundColor: 'rgba(14,18,24,0.90)',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.14)',
  },
  tabItem: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 8,
    borderRadius: 100,
    gap: 4,
  },
  tabItemActive: {
    backgroundColor: 'rgba(16,185,129,0.18)',
  },
  tabLabel: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    color: '#6B7280',
    fontSize: 11,
    fontWeight: '500',
    marginTop: 2,
  },
  tabLabelActive: {
    color: '#10B981',
    fontWeight: '600',
  },
  /* Overlay Panels */
  overlayPanel: {
    position: 'absolute',
    bottom: 90,
    width: '90%',
    alignSelf: 'center',
    borderRadius: 24,
    padding: 24,
    zIndex: 25,
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.1)',
  },
  overlayHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 20,
  },
  overlayTitle: {
    color: '#fff',
    fontSize: 20,
    fontWeight: 'bold',
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
  },
  projectCard: {
    backgroundColor: 'rgba(255,255,255,0.05)',
    padding: 16,
    borderRadius: 16,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.05)',
  },
  projectTitle: {
    color: '#fff',
    fontSize: 16,
    fontWeight: '500',
    marginBottom: 8,
  },
  projectDate: {
    color: '#888',
    fontSize: 13,
    marginBottom: 12,
  },
  projectTags: {
    flexDirection: 'row',
    gap: 8,
  },
  projectTag: {
    backgroundColor: 'rgba(16,185,129,0.15)',
    color: '#10B981',
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 8,
    fontSize: 12,
    fontWeight: '600',
  }
});
