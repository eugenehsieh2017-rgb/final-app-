import React, { useEffect, useState } from 'react';
import { View, Text, StyleSheet, TouchableOpacity, TextInput, Image, SafeAreaView, Platform, ImageBackground, Modal, ScrollView } from 'react-native';
import { theme } from '../theme';

const GOOGLE_LOGO = 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA0OCA0OCI+PHBhdGggZmlsbD0iI0VBNDMzNSIgZD0iTTI0IDkuNWMyLjkgMCA1LjUgMS4xIDcuNSAzLjFsNS42LTUuNkMzMy45IDMuNiAyOS40IDEuNSAyNCAxLjUgMTQuOCAxLjUgNi45IDcuMSAzLjIgMTUuM2w2LjcgNS4yQzExLjUgMTQuMSAxNy4yIDkuNSAyNCA5LjV6Ii8+PHBhdGggZmlsbD0iIzQyODVGNCIgZD0iTTQ2LjEgMjQuNWMwLTEuNi0uMS0zLjItLjQtNC43SDI0djkuMWgxMi40Yy0uNiAzLTIuNCA1LjUtNS4yIDcuM2w2LjYgNS4xYzMuOS0zLjYgNi4zLTguOCA2LjMtMTUuOHoiLz48cGF0aCBmaWxsPSIjRkJCQzA1IiBkPSJNMTAuMiAyMC41Yy0uNSAxLjUtLjggMy4yLS44IDQuOXMuMyAzLjQuOCA0LjlsLTYuNyA1LjJDMS45IDMxLjYgMSAyNy45IDEgMjQuNXMuOS03LjEgMi41LTEwLjJsNi43IDUuMnoiLz48cGF0aCBmaWxsPSIjMzRBODUzIiBkPSJNMjQgNDcuNWM2LjUgMCAxMS45LTIuMSAxNS44LTUuOGwtNi42LTUuMWMtMi4xIDEuNC00LjkgMi4zLTkuMiAyLjMtNy4xIDAtMTIuNy00LjYtMTQuOC0xMC45bC02LjcgNS4yQzYuOSA0Mi45IDE0LjggNDcuNSAyNCA0Ny41eiIvPjwvc3ZnPg==';
const APPLE_LOGO = 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNzAgMTcwIj48cGF0aCBkPSJNMTIxLjcgMTE0LjRjLS4yIDE5LjkgMTYuNSAyNi4zIDE2LjYgMjYuNC0uMS40LTIuNiA4LjktOC4zIDE3LjItNC45IDcuMS0xMCAxNC4yLTE3LjggMTQuNC03LjYuMi0xMC00LjUtMTguNy00LjUtOC44IDAtMTEuNCA0LjMtMTguNiA0LjctNy43LjQtMTMuNC03LjUtMTguMy0xNC42LTEwLjItMTQuOC0xOC4yLTM5LjktOC4yLTU1IDE1LjIgMjIuNyAzNiAyMi45IDQzLjUgMjIuOSA3LjYgMCAxNC44LTQuNiAxOS00LjYgNC4zIDAgMTIuNyA1LjQgMjEuNyA1LjEgNS44LS4xIDEwLjgtMS45IDE0LjQtNC42LTQuNS0yLjktMTAuNy04LjItMTAuOC0xNy40ek0xMTAuNyA1MS45YzMuOS00LjggNi41LTExLjUgNS44LTE4LjItNS44LjItMTMuIDMuOS0xNy4xIDguNi0zLjIgMy44LTYuNCAxMC42LTUuNiAxNy4zIDYuNS41IDEzLTQuMSAxNi45LTcuN3oiLz48L3N2Zz4=';

export default function SignIn({ onLogin }) {
  const [modalVisible, setModalVisible] = useState(false);
  const [modalContent, setModalContent] = useState('');

  useEffect(() => {
    if (Platform.OS === 'web') {
      const link = document.createElement('link');
      link.href = 'https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600;800&display=swap';
      link.rel = 'stylesheet';
      document.head.appendChild(link);
    }
  }, []);

  return (
    <ImageBackground 
      source={{ uri: 'https://images.unsplash.com/photo-1451187580459-43490279c0fa?q=80&w=1080' }} 
      style={styles.backgroundImage}
      resizeMode="cover"
    >
      <View style={styles.overlay}>
        <View style={styles.glassPanel}>
          
          {/* Title */}
          <Text style={styles.mainTitle}>Hermes Geo Expert Console</Text>
          
          {/* Header Section */}
          <View style={styles.headerSection}>
            <Text style={styles.loginTitle}>登入</Text>
            <Text style={styles.loginSubtitle}>輸入電子郵件以登入帳號</Text>
          </View>

          {/* Input & Primary Button */}
          <View style={styles.formSection}>
            <TextInput 
              style={styles.input} 
              placeholder="email@domain.com"
              placeholderTextColor="rgba(255,255,255,0.4)"
              keyboardType="email-address"
              autoCapitalize="none"
            />
            <TouchableOpacity style={styles.primaryButton} onPress={onLogin}>
              <Text style={styles.primaryButtonText}>繼續</Text>
            </TouchableOpacity>
          </View>

          {/* Divider */}
          <View style={styles.dividerContainer}>
            <View style={styles.dividerLine} />
            <Text style={styles.dividerText}>或</Text>
            <View style={styles.dividerLine} />
          </View>

          {/* Social Buttons */}
          <View style={styles.socialContainer}>
            <TouchableOpacity style={styles.socialButton} onPress={onLogin}>
              <Image source={{ uri: GOOGLE_LOGO }} style={styles.socialIcon} resizeMode="contain" />
              <Text style={styles.socialButtonText}>Google登入</Text>
            </TouchableOpacity>

            <TouchableOpacity style={styles.socialButton} onPress={onLogin}>
              <Image source={{ uri: APPLE_LOGO }} style={styles.socialIcon} resizeMode="contain" />
              <Text style={styles.socialButtonText}>Apple登入</Text>
            </TouchableOpacity>
          </View>

          {/* Footer */}
          <Text style={styles.footerText}>
            點擊繼續即表示您同意
            <Text style={styles.linkText} onPress={() => { setModalContent('terms'); setModalVisible(true); }}>服務條款</Text>
            及
            <Text style={styles.linkText} onPress={() => { setModalContent('privacy'); setModalVisible(true); }}>隱私政策</Text>
          </Text>

        </View>
      </View>

      <Modal visible={modalVisible} transparent={true} animationType="fade">
        <View style={styles.modalOverlay}>
          <View style={styles.modalContent}>
            <View style={styles.modalHeader}>
              <Text style={styles.modalTitle}>{modalContent === 'terms' ? '服務條款 (Terms of Service)' : '隱私政策 (Privacy Policy)'}</Text>
              <TouchableOpacity onPress={() => setModalVisible(false)}>
                <Text style={styles.closeButton}>✕</Text>
              </TouchableOpacity>
            </View>
            <ScrollView style={styles.modalBody}>
              {modalContent === 'terms' ? (
                <Text style={styles.modalText}>
                  1. 認知與接受條款{'\n'}
                  TerraMind 係依據本服務條款提供空間運算與分析服務。當您使用本服務時，即表示您已閱讀、瞭解並同意接受本服務條款之所有內容。{'\n\n'}
                  2. 使用者的守法義務及承諾{'\n'}
                  您承諾絕不為任何非法目的或以任何非法方式使用本服務，並承諾遵守中華民國相關法規及一切使用網際網路之國際慣例。您同意不進行任何破壞或干擾 TerraMind 空間引擎運作之行為。{'\n\n'}
                  3. 服務之停止、中斷{'\n'}
                  本系統將依一般合理之技術及方式，維持系統及服務之正常運作。但在進行系統維護、更新或遇不可抗力之因素時，本公司有權可以暫停或中斷提供本服務。{'\n\n'}
                  4. 資料正確性{'\n'}
                  TerraMind 提供的所有空間法規數據與面積試算僅供初步評估參考，不具法律效力。最終建築開發計畫仍須以當地主管機關核准為準。
                </Text>
              ) : (
                <Text style={styles.modalText}>
                  1. 隱私權保護政策的適用範圍{'\n'}
                  隱私權保護政策內容，包括本平台如何處理在您使用 GeoJSON 上傳、空間框選及相關服務時收集到的個人識別與專案資料。{'\n\n'}
                  2. 個人資料的蒐集、處理及利用方式{'\n'}
                  當您造訪本網站或使用本網站所提供之功能服務時，我們將視該服務功能性質，請您提供必要的個人資料（如 Email 等）。您上傳至 Data Center 的圖資將僅用於您的個人專案運算，系統絕不私自作為其他商業用途。{'\n\n'}
                  3. 資料之保護{'\n'}
                  本網站主機均設有防火牆、防毒系統等相關的各項資訊安全設備及必要的安全防護措施，以嚴格保護您的專案資料與空間隱私。未經您的同意，我們絕不向第三方透露您的地理運算紀錄。
                </Text>
              )}
            </ScrollView>
          </View>
        </View>
      </Modal>
    </ImageBackground>
  );
}

const styles = StyleSheet.create({
  backgroundImage: {
    flex: 1,
    width: '100%',
    height: '100%',
  },
  overlay: {
    flex: 1,
    backgroundColor: 'rgba(0, 5, 15, 0.4)', // Dark space overlay
    justifyContent: 'center',
    alignItems: 'center',
    padding: 20,
  },
  glassPanel: {
    width: '100%',
    maxWidth: 420,
    paddingHorizontal: 40,
    paddingVertical: 50,
    borderRadius: 32,
    alignItems: 'center',
    ...(Platform.OS === 'web' ? {
      backgroundColor: 'rgba(15, 20, 25, 0.35)', 
      backdropFilter: 'blur(24px)',
      WebkitBackdropFilter: 'blur(24px)',
      borderWidth: 1,
      borderColor: 'rgba(255,255,255,0.15)',
      borderTopColor: 'rgba(255,255,255,0.35)', 
      borderLeftColor: 'rgba(255,255,255,0.25)',
      boxShadow: '0 25px 50px rgba(0, 0, 0, 0.7)'
    } : { backgroundColor: 'rgba(20,20,20,0.85)' }),
  },
  mainTitle: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    fontSize: 26,
    fontWeight: '800',
    color: '#FF9900',
    marginBottom: 40,
    textAlign: 'center',
    textShadowColor: 'rgba(255, 153, 0, 0.3)',
    textShadowOffset: { width: 0, height: 4 },
    textShadowRadius: 10,
    letterSpacing: 1,
  },
  headerSection: {
    alignItems: 'center',
    marginBottom: 24,
    width: '100%',
  },
  loginTitle: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    fontSize: 22,
    fontWeight: '700',
    color: '#FFFFFF',
    marginBottom: 8,
  },
  loginSubtitle: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    fontSize: 14,
    color: 'rgba(255,255,255,0.7)',
  },
  formSection: {
    width: '100%',
    marginBottom: 24,
  },
  input: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    width: '100%',
    height: 52,
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.2)',
    borderRadius: 12,
    paddingHorizontal: 16,
    fontSize: 15,
    backgroundColor: 'rgba(255, 255, 255, 0.05)', // Frosted glass input
    marginBottom: 16,
    color: '#FFFFFF',
  },
  primaryButton: {
    width: '100%',
    height: 52,
    backgroundColor: '#FFFFFF', // High contrast CTA
    borderRadius: 12,
    justifyContent: 'center',
    alignItems: 'center',
    shadowColor: '#fff',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.2,
    shadowRadius: 10,
  },
  primaryButtonText: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    color: '#000000',
    fontSize: 16,
    fontWeight: '700',
  },
  dividerContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    width: '100%',
    marginBottom: 24,
  },
  dividerLine: {
    flex: 1,
    height: 1,
    backgroundColor: 'rgba(255,255,255,0.15)',
  },
  dividerText: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    color: 'rgba(255,255,255,0.5)',
    paddingHorizontal: 16,
    fontSize: 13,
  },
  socialContainer: {
    width: '100%',
    gap: 12,
    marginBottom: 30,
  },
  socialButton: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    width: '100%',
    height: 50,
    backgroundColor: 'rgba(255, 255, 255, 0.1)', // Frosted social buttons
    borderRadius: 12,
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.15)',
  },
  socialIcon: {
    width: 20,
    height: 20,
    marginRight: 10,
  },
  socialButtonText: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    fontSize: 15,
    color: '#FFFFFF',
    fontWeight: '600',
  },
  footerText: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    fontSize: 12,
    color: 'rgba(255,255,255,0.5)',
    textAlign: 'center',
  },
  linkText: {
    color: '#10B981', // Theme primary green for links
    fontWeight: '600',
  },
  modalOverlay: {
    flex: 1,
    backgroundColor: 'rgba(0,0,0,0.75)',
    justifyContent: 'center',
    alignItems: 'center',
    padding: 20,
  },
  modalContent: {
    width: '100%',
    maxWidth: 500,
    backgroundColor: '#1E1E1E',
    borderRadius: 16,
    padding: 24,
    maxHeight: '80%',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.1)',
  },
  modalHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 16,
  },
  modalTitle: {
    fontFamily: Platform.OS === 'web' ? 'Outfit, sans-serif' : undefined,
    fontSize: 20,
    fontWeight: 'bold',
    color: '#fff',
  },
  closeButton: {
    fontSize: 22,
    color: '#888',
    padding: 4,
  },
  modalBody: {
    flex: 1,
  },
  modalText: {
    fontSize: 15,
    lineHeight: 26,
    color: '#ccc',
  },
});
