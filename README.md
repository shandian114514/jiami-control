# 鍢夌背鏅烘帶 (JiaMi Control)

绫冲璁惧妗岄潰鎺у埗绔?路 绗笁鏂归潪瀹樻柟宸ュ叿 路 浣滆€咃細闂數 (Lightning)

> PySide6 + qfluentwidgets锛學indows 10/11 x64銆?> 鎵爜鐧诲綍銆佽澶囧紑鍏炽€佹俯婀垮害璇绘暟銆佺┖璋冩娊婀裤€佹憚鍍忓ご绐楀彛銆佹墜鍔ㄥ満鏅€佸叏灞€蹇嵎閿€?> Token 鍙瓨 Windows 鍑嵁绠＄悊鍣紙keyring锛夛紝鏃ュ織鑷姩鑴辨晱锛屼笉钀芥槑鏂囥€?
## 鍔熻兘

- 绫冲 App 鎵爜鐧诲綍锛岀櫥褰曟€佸瓨 Windows Credential Manager
- 璁惧鍒楄〃 / 鎴块棿 / 鍦烘櫙 / 绫诲瀷椤?/ 璁惧澧?- 寮€鍏炽€佷寒搴︺€佽壊娓┿€佺洰鏍囨俯搴︺€佺獥甯樺紑鍚?- 娓╂箍搴︺€佸姛鐜囥€佽兘鑰楄鏁?- 鎽勫儚澶寸獥鍙ｃ€佹墜鍔ㄥ満鏅€佸畾鏃朵换鍔°€佸叏灞€鐑敭
- 妗岄潰娴獥锛堣澶囥€佹椂閽熴€佷究绛俱€侀瀛愩€佽鏁板櫒绛夛級
- 鍏ㄥ睆娓告垙鑷姩闅愯棌锛岄€€鍑哄悗鎭㈠
- 搴旂敤閿併€佹墭鐩樸€佸紑鏈哄惎鍔紙鍙€夛級

## 杩愯

```powershell
pip install -r requirements.txt
python main.py
```

瑕佹眰 Python 鈮?3.10锛學indows 10 1809+ / Windows 11锛?4 浣嶃€?
棣栨杩愯寮瑰嚭浜岀淮鐮侊紝鐢ㄧ背瀹?App 鎵爜銆傚嚟鎹啓鍏?Windows 鍑嵁绠＄悊鍣紝鏈嶅姟鍚?`JiaMiControl`銆?
## 鏋勫缓

```powershell
pip install pyinstaller
pyinstaller --noconfirm JiaMiControl.spec
pyinstaller --noconfirm JiaMiControlSetup.spec
```

浜х墿鍦?`dist/`銆傚畨瑁呭櫒榛樿瀹夎鍒?`%LOCALAPPDATA%\Programs\鍢夌背鏅烘帶`锛屽垱寤烘闈?寮€濮嬭彍鍗曞揩鎹锋柟寮忥紱寮€鏈哄惎鍔ㄩ粯璁ゅ叧闂€?
## 鍗歌浇

杩愯 `鍗歌浇鍢夌背鏅烘帶.exe`銆傚嵏杞戒細娓呴櫎 Windows 鍑嵁绠＄悊鍣ㄩ噷鐨勭背瀹剁櫥褰?token锛岃澶囬厤缃拰鏈湴璁板綍淇濈暀鍦?`%LOCALAPPDATA%\JiaMiControl`銆?
## 娴嬭瘯

```powershell
$env:QT_QPA_PLATFORM='offscreen'
python tests_control_fixtures.py
python tests_ui_fixtures.py
```

娴嬭瘯鍙娇鐢ㄤ吉璁惧/浼満鏅紝涓嶅悜鐪熷疄璁惧銆佽矾鐢辨垨缃戝叧涓嬪彂鎺у埗銆?
## 璁稿彲璇?
鏈」鐩互 **GNU GPL-3.0** 鍙戝竷锛岃 `LICENSE`銆?
渚濊禆锛?
- PySide6 / Qt锛歀GPL-3.0
- qfluentwidgets锛欸PL-3.0

鍥犱负 qfluentwidgets 鏄?GPL-3.0锛岄棴婧愬垎鍙戝墠蹇呴』鍗曠嫭纭鎺堟潈锛涙湰浠撳簱鎸?GPL-3.0 寮€婧愬彂甯冦€?
## 鍏嶈矗澹版槑

鏈蒋浠舵槸绗笁鏂广€侀潪瀹樻柟宸ュ叿锛屼笌灏忕背/绫冲鍙婂叾鍏宠仈鍏徃鏃犻毝灞炪€佷唬鐞嗘垨鎺堟潈鍏崇郴銆?
浠呯敤浜庢帶鍒朵綘鏈汉鎵€鏈夋垨宸茶幏寰楁槑纭巿鏉冪殑璁惧锛涜鍕跨敤浜庤繚娉曘€佷镜鍏ャ€佸共鎵颁粬浜鸿澶囨垨浠讳綍鍗遍櫓鐢ㄩ€斻€備娇鐢ㄩ闄╃敱浣跨敤鑰呰嚜琛屾壙鎷呫€?

