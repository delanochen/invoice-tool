(() => {
  'use strict';
  const en = {
    "全部删除":"Delete all",
    "归并旧草稿":"Reconcile old drafts",
    "请先选择工单。":"Select a work order first.",
    "没有需要归并的旧草稿。":"No old drafts to reconcile.",
    "旧草稿已归并并上传。":"Old drafts reconciled and uploaded.",
    "部分旧草稿尚未上传，请检查网络后重试。":"Some old drafts are still pending. Check the network and retry.",
    "待保存设备记录":"Pending device record",
    "设备素材照，待归入设备组":"Equipment source photo, pending grouping",
    "维修前照片，待结案上传":"Before-repair photo, pending closeout upload",
    "维修后照片，待结案上传":"After-repair photo, pending closeout upload",
    "维修前照片，待上传":"Before-repair photo, pending upload",
    "维修后照片，待上传":"After-repair photo, pending upload",
    '第一步：请先验证水印时间调整密码，验证通过后进入时间设定。':'Step 1: verify the watermark-time password first, then set the time.',
    '第二步：设置后本组照片的水印将使用您设置的时间（精确到分钟，系统会自动附加随机的秒数；上传完成后恢复系统时间）。':'Step 2: photos in this batch will use the time you set (minute precision; a random number of seconds is added automatically; system time resumes after upload).',
    '验证并继续':'Verify and continue',
    '请输入水印时间调整密码。':'Enter the watermark-time adjustment password.',
    '密码错误，请重试。':'Incorrect password. Try again.',
    '设置后本组照片使用该时间；上传完成后自动恢复系统时间。':'This batch will use the time you set; system time resumes after upload.',
    '水印时间已设置为 ':'Watermark time set to ',
    '（秒数已随机），本组照片使用该时间；上传完成后恢复系统时间。':' (seconds randomized). This batch uses this time; system time resumes after upload.',
    "确认删除全部待上传照片？":"Delete all pending photos?",
    "张照片将从当前账号的本机草稿中删除。":"photos will be deleted from this account’s local drafts.",
    "此操作无法撤销。不会删除手机相册或已上传到服务器的照片。":"This cannot be undone. Photos in your device gallery or already on the server will remain.",
    "确认全部删除":"Confirm delete all",
    "已删除当前账号的全部待上传草稿。":"All pending drafts for the current account have been deleted.",
    "删除失败：":"Deletion failed: ",

    "选择拍摄日期":"Choose capture date",
    "未识别到唯一的拍摄日期，请确认后上传。":"No unique capture date was found. Confirm the date to upload.",
    "待确认日期的照片":"Photo requiring capture date",
    "拍摄日期":"Capture date",
    "确认日期并上传":"Confirm date and upload",
    "暂不上传":"Upload later",
    "请选择照片的拍摄日期。":"Choose the photo capture date.",
    "照片日期识别暂时失败，请重试。":"Photo date detection failed. Please retry.",
    "请选择有效的拍摄日期。":"Choose a valid capture date.",
    "上传时识别拍摄日期":"Capture date detected during upload",
    "正在识别水印和 EXIF 拍摄日期…":"Detecting watermark and EXIF capture date…",

    '铭牌号（Machine Number，必填）':'Machine Number (required)','上传照片默认保留原图水印，不再添加系统水印。':'Uploaded photos keep their original watermarks; no system watermark is added.','支持相册多选。点击完成后上传原文件，由服务器压缩归档。':'Select multiple photos. Tap Finish to upload originals for server compression and archiving.',
    '拍照或上传':'Take photos or upload','上传':'Upload','选择照片上传':'Select photos to upload',
    '点击“打开相机”即确认本组信息并同意拍照。':'Tap “Open camera” to confirm this batch’s details and agree to take photos.',
    '本组设备信息已确认。':'Equipment details confirmed for this batch.',
    '无法打开相机，请检查相机权限，或切换到“上传”选择照片。':'Unable to open the camera. Check camera permissions or switch to Upload to select photos.',
    '请将13位铭牌号对准取景框，系统将自动识别。':'Center the 13-character nameplate number in the frame. Recognition starts automatically.','自动识别中，请保持13位字母或数字清晰并完整位于框内。':'Scanning automatically. Keep all 13 letters or digits sharp and inside the frame.',
    '将13位字母或数字放入框内':'Place the 13-character number inside the frame',
    '请确认铭牌号':'Confirm nameplate number','请与设备铭牌逐位核对，确认后才会用于后续照片。':'Compare every character with the equipment nameplate. It will be used for later photos only after confirmation.','确认使用':'Confirm and use','重新识别':'Scan again','手工输入':'Enter manually','上一张':'Previous photo','下一张':'Next photo',
    '请将铭牌放大并对准取景框，然后点击“识别铭牌”。':'Move closer and center the nameplate, then tap “Scan nameplate”.','保存到手机相册':'Save to phone photos','请在系统菜单中选择“存储图像”或“保存到照片”。':'Choose “Save Image” or “Save to Photos” in the system menu.','照片已交给手机保存；请在“下载”中确认并移入相册。':'The photo was sent to your phone. Check Downloads and move it to Photos.','无法打开手机保存菜单：':'Unable to open the phone save menu: ',
    '全部工单':'All work orders',
    '当前定位精度较低（±':'Location accuracy is low (±','米）。':' m).','当前工单的站点还没有坐标。':'The selected work order site has no coordinates.','当前位置距离所选工单站点约 ':'The current location is about ',' 公里。':' km from the selected work order site.',' 照片仍保存到 ':' Photos will still be saved to ','；如需更换，请先关闭相机。':'; close the camera before changing the order.',
    '现场工作':'Field Work','正在连接':'Connecting','使用员工账号登录':'Sign in with employee account','照片自动归入现有系统的工单文件夹。':'Photos are filed automatically in the selected work order.','登录系统':'Sign in','记录现场':'Record field work','当前工单':'Current work order','请选择工单':'Select a work order','同一站点可有多个工单。定位异常只会提醒，照片始终归入你明确选中的工单。':'A site may have multiple work orders. Location differences only trigger a warning; photos stay with your selected order.','Technician（施工员）':'Technician','本组照片类型':'Photo type for this batch','设备照片':'Equipment photos','非设备照片':'General photos','请选择照片类型。':'Select a photo type.','水印时间':'Watermark time','使用当前系统时间':'Use current system time','调整密码':'Adjustment password','验证密码':'Verify password','水印开始时间':'Watermark start time','使用当前系统时间。':'Using current system time.','当前设备':'Current equipment','铭牌号（Machine Number）':'Nameplate number (Machine Number)','识别或输入一次':'Scan or enter once','位置号':'Position number','例如：B6-1（可留空）':'Example: B6-1 (optional)','集装箱号':'Container number','可留空':'Optional','已更换水泵保险编号':'Replaced pump fuse numbers','例如：1/2/3/4/5（可留空）':'Example: 1/2/3/4/5 (optional)','此设备没有编号':'This equipment has no number','识别铭牌':'Scan nameplate','确认并连续拍摄':'Confirm and continue shooting','下一台设备':'Next equipment','拍照前必须确认设备；条码或二维码可自动识别。':'Confirm the equipment before shooting. Barcodes and QR codes can be scanned automatically.','正在定位…':'Locating…','重新定位':'Refresh location','刚拍摄的照片预览':'Captured photo preview','选择工单，打开相机':'Select an order and open the camera','照片将压缩、加水印并保存为本机草稿':'Photos are compressed, watermarked, and saved as local drafts','打开相机':'Open camera','拍照并保存':'Take and save photo','关闭相机':'Close camera','工作备注':'Work notes','例如：设备铭牌、参数界面、更换部件':'Example: nameplate, parameter screen, replaced part','所选原照片已有水印，不再添加系统水印':'Selected photos already have a watermark; do not add another','拍照 / 从相册多选':'Camera / select multiple photos','选择照片后将在这里显示处理进度。':'Processing progress appears here after selection.','支持 iPhone 和 Android 相册多选。勾选原图已有水印后，手机不压缩，点击完成上传原文件，由服务器压缩归档。':'Supports multiple selection on iPhone and Android. For already-watermarked photos, originals are uploaded and compressed by the server.','待上传照片':'Pending photos','重试上传':'Retry upload','照片先保存在本机。点击缩略图可放大或删除；点击完成后统一上传。':'Photos are saved locally first. Tap a thumbnail to enlarge or delete it, then finish to upload the batch.','请先拍照或选择照片':'Take or select photos first','我的工单':'My work orders','刷新':'Refresh','按距当前位置的远近排列。同一站点可有多个工单，请确认编号。':'Sorted by distance. A site may have several work orders; verify the order number.','搜索工单、站点或客户':'Search orders, sites, or customers','搜索工单':'Search work orders','没有对应工单？':'No matching work order?','新建工单':'Create work order','申请新建工单':'Request a new work order','联网后新建或申请；确认工单后再拍照归档。':'Connect to create or request an order, then confirm it before taking photos.','照片台账':'Photo register','查询':'Search','关键词':'Keywords','工单、客户、站点、员工、设备信息、备注':'Order, customer, site, employee, equipment, or notes','开始日期':'Start date','结束日期':'End date','查询照片':'Search photos','导出照片台账':'Export photo register','设备维修清单':'Equipment repair list','我的':'Me','界面语言':'Interface language','照片归档时区':'Photo archive time zone','例如 Europe/Amsterdam':'Example: Europe/Amsterdam','默认使用手机时区。出差时请确认与现场一致；补传不会改变拍摄日期。':'Uses the phone time zone by default. Confirm the site time zone when traveling; later uploads keep the capture date.','添加到主屏幕':'Add to Home Screen','iPhone：在 Safari 分享菜单选择“添加到主屏幕”。':'iPhone: choose “Add to Home Screen” in Safari’s Share menu.','后台定位和上传可能暂停，回到这里后会继续。':'Location and uploads may pause in the background and resume when you return.','进入管理系统':'Open management system','退出登录':'Sign out','现场工作导航':'Field work navigation','拍照':'Camera','工单':'Orders','台账':'Register','请确认现场与工单':'Confirm site and work order','仍使用当前工单的原因':'Reason for keeping this order','例如：现场范围较大':'Example: large work site','选择 / 新建工单':'Select / create order','确认当前工单':'Keep current order','取消':'Cancel','站点和工作说明':'Site and work description','提交申请':'Submit request','照片预览':'Photo preview','草稿照片':'Draft photo','删除这张':'Delete photo','关闭':'Close','保存 / 分享':'Share / Save','保存照片':'Save photo',
    '新设备：请扫描或输入编号，然后确认。':'New equipment: scan or enter the number, then confirm.','新设备：请扫描或输入编号，然后点击“打开相机”。':'New equipment: scan or enter the number, then tap “Open camera”.','填写或识别设备信息后，点击“打开相机”即确认本组信息。':'Enter or scan the equipment information, then tap “Open camera” to confirm this batch.','设备信息已确认，正在打开相机。':'Equipment information confirmed. Opening camera.','请输入设备编号，或勾选“此设备没有编号”。':'Enter an equipment number or select “This equipment has no number”.','设备已确认，可以连续拍摄。':'Equipment confirmed. You can continue taking photos.','当前组已有照片，请先完成上传或删除后再更换类型。':'This batch contains photos. Upload or delete them before changing type.','设备照片：需确认 Machine Number。':'Equipment photos: confirm the Machine Number.','非设备照片：不显示铭牌号、位置号和集装箱号。':'General photos: nameplate, position, and container numbers are hidden.','密码正确，可以调整本组水印时间。':'Password accepted. You can adjust this batch’s watermark time.','密码错误。':'Incorrect password.','水印时间调整密码错误。':'Incorrect watermark-time password.','无法读取相机画面':'Unable to read the camera image','正在识别铭牌，请保持相机对准设备编号…':'Scanning nameplate. Keep the camera pointed at the equipment number…','铭牌识别失败':'Nameplate recognition failed','没有识别到 Machine Number，请靠近铭牌重试或手工输入。':'No Machine Number found. Move closer and retry, or enter it manually.','手机存储写入失败':'Unable to save to phone storage','请登录':'Sign in required','请使用有工单权限的员工账号登录。':'Sign in with an employee account that can access work orders.','服务器暂时不可用':'Server is temporarily unavailable','无法保存离线登录资料，请检查手机存储空间。':'Unable to save offline session data. Check phone storage.','在线':'Online','首次使用需要联网登录。':'First use requires an online sign-in.','离线暂存':'Offline storage','暂时无法连接系统。使用最近同步的工单，照片先保存在本机。':'Cannot reach the system. Recent orders remain available and photos will be stored locally.','请先选择照片所属工单。':'Select the work order for these photos.','站点坐标未设置':'Site coordinates unavailable','没有符合条件的工单，请新建或申请。':'No matching work orders. Create or request one.','设备不支持定位。':'Location is not supported on this device.','定位不可用':'Location unavailable','正在检查位置…':'Checking location…','定位失败，请允许定位后重试':'Location failed. Allow location access and retry.','请允许定位，并重新检查位置。':'Allow location access and check again.','请填写确认原因':'Enter a confirmation reason','请先选择“设备照片”或“非设备照片”。':'Select Equipment photos or General photos first.','请先验证水印时间调整密码。':'Verify the watermark-time password first.','请先识别或输入 Machine Number 并确认。':'Scan or enter the Machine Number and confirm it first.','请先在上方选择工单。':'Select a work order above.','无法打开实时相机，可使用下方“系统相机 / 选择照片”。请检查相机权限。':'Unable to open the live camera. Use the camera/photo picker below and check camera permission.','请先确认本组照片类型和设备信息。':'Confirm the batch photo type and equipment information first.','账号已改变，请重新拍照。':'The account changed. Take the photo again.','请选择有效的水印开始时间。':'Select a valid watermark start time.','请选择施工员。':'Select a technician.','相机尚未准备好，请重试。':'Camera is not ready. Try again.','照片压缩失败':'Photo compression failed','照片功能尚未准备好，请稍后重试。':'Photo features are not ready. Try again shortly.','没有待上传照片。':'No pending photos.','保存备份到手机':'Save backup to phone','保留原图水印':'Keep original watermark','系统生成水印':'System watermark','本机草稿':'Local draft','非设备照片':'General photo','登录已过期或权限已改变。照片仍留在本机，请重新登录拍摄账号。':'Your session expired or permissions changed. Photos remain on this device; sign in again.','上传未成功':'Upload failed','暂时无法上传，照片仍保留在本机。':'Unable to upload now. Photos remain on this device.','部分照片尚未上传，请检查网络后重试。':'Some photos were not uploaded. Check the network and retry.','请选择下一组照片类型。':'Select the next batch’s photo type.','本组照片已全部上传，请选择下一组照片类型。':'This batch has been uploaded. Select the next photo type.','请重新登录后查询台账。':'Sign in again to view the register.','查询失败':'Search failed','工单照片':'Work-order photo','坐标：未检查':'Coordinates: not checked','现场地址：':'Site address: ','铭牌号：':'Nameplate: ','位置号：':'Position: ','集装箱号：':'Container: ','水泵保险：':'Pump fuses: ','拍摄：':'Captured: ','施工员：':'Technician: ','实际拍摄：':'Captured by: ','接收：':'Received: ','现场相机':'Field camera','系统相机 / 选图':'Camera / photo picker','台账需要联网查看。待上传照片请到“拍照”页面查看。':'The register requires a network connection. View pending photos on the Camera page.','新建工单申请需要联网。':'A network connection is required to request an order.','提交失败，请确认登录和网络后重试。':'Submission failed. Check your sign-in and network, then retry.','申请已发送给管理员和经理。':'Request sent to administrators and managers.','编号已修改，请重新确认。':'Number changed. Confirm again.','编号已修改，请点击“打开相机”确认。':'Number changed. Tap “Open camera” to confirm.','位置号已修改，请点击“打开相机”确认。':'Position changed. Tap “Open camera” to confirm.','集装箱号已修改，请点击“打开相机”确认。':'Container number changed. Tap “Open camera” to confirm.','水泵保险编号已修改，请点击“打开相机”确认。':'Pump fuse numbers changed. Tap “Open camera” to confirm.','位置号已修改，请重新确认。':'Position changed. Confirm again.','集装箱号已修改，请重新确认。':'Container number changed. Confirm again.','水泵保险编号已修改，请重新确认。':'Pump fuse numbers changed. Confirm again.','请输入密码并设置水印开始时间。':'Enter the password and set the watermark start time.','已删除本机草稿照片。':'Local draft deleted.','账号已退出，请重新登录。':'You have signed out. Sign in again.','离线界面尚未准备好，请联网重新打开一次。':'Offline mode is not ready. Reopen once while online.','无法准备现场工作界面：':'Unable to prepare Field Work: ','已锁定：':'Locked: ','无铭牌号':'No nameplate number',' · 位置 ':' · Position ',' · 集装箱 ':' · Container ',' · 水泵保险 ':' · Pump fuses ','。后续照片沿用；换设备请点“下一台设备”。':'. Later photos will reuse these values; tap “Next equipment” to change.','自动识别到：':'Automatically detected: ','。请核对后确认。':'. Verify and confirm.','。请核对后点击“打开相机”。':'. Verify it, then tap “Open camera”.','，请核对后打开相机。':', verify it, then open the camera.','识别到：':'Detected: ','。请核对设备编号后点击确认。':'. Verify the equipment number, then confirm.','已识别设备编号 ':'Equipment number detected: ','已跳过位置检查，正在准备处理 ':'Location check skipped. Preparing ','正在检查位置并准备处理 ':'Checking location and preparing ',' 张照片…':' photos…','正在处理第 ':'Processing ','已保存 ':'Saved ',' 张本机草稿，请点击下方完成按钮上传。':' local drafts. Tap Finish below to upload.','系统版本 V':'System version V',' 张照片':' photos','，结果较多，请缩小日期范围':'; narrow the date range to see fewer results','坐标：':'Coordinates: ','现场坐标：':'Site coordinates: ','站点：':'Site: ','工作说明：':'Work description:',
    "照片":"Photos",
    "工单":"Order",
    "客户":"Customer",
    "站点":"Site",
    "铭牌号":"Nameplate",
    "施工员":"Technician",
    "实际拍摄账号":"Capture account",
    "拍摄时间":"Capture time",
    "接收时间":"Received time",
    "水印":"Watermark",
    "现场位置":"Site location",
    "备注":"Notes",
    "来源":"Source",
    "维修前故障信息":"Fault information before repair",
    "识别结果较长，已保留前 4000 字，请核对。":"The reading is long; the first 4000 characters were kept. Please check them."
  };
  const es = {
    '第一步：请先验证水印时间调整密码，验证通过后进入时间设定。':'Paso 1: verifique la contraseña de ajuste de hora; después podrá fijar la hora.',
    '第二步：设置后本组照片的水印将使用您设置的时间（精确到分钟，系统会自动附加随机的秒数；上传完成后恢复系统时间）。':'Paso 2: las fotos de este lote usarán la hora indicada (precisión de minutos; se añaden segundos aleatorios automáticamente; la hora del sistema se restaura tras subir).',
    '验证并继续':'Verificar y continuar',
    '请输入水印时间调整密码。':'Introduzca la contraseña de ajuste de hora.',
    '密码错误，请重试。':'Contraseña incorrecta. Inténtelo de nuevo.',
    '设置后本组照片使用该时间；上传完成后自动恢复系统时间。':'Este lote usará la hora indicada; la hora del sistema se restaura tras subir.',
    '（秒数已随机），本组照片使用该时间；上传完成后恢复系统时间。':' (segundos aleatorios). Este lote usa esta hora; la hora del sistema se restaura tras subir.',
    '请将13位铭牌号对准取景框，系统将自动识别。':'Centre los 13 caracteres de la placa en el marco. El reconocimiento comenzará automáticamente.','自动识别中，请保持13位字母或数字清晰并完整位于框内。':'Reconocimiento automático en curso. Mantenga los 13 caracteres nítidos y dentro del marco.',
    '将13位字母或数字放入框内':'Coloque los 13 caracteres dentro del marco',
    '请确认铭牌号':'Confirme el número de placa','请与设备铭牌逐位核对，确认后才会用于后续照片。':'Compare cada carácter con la placa. Solo se usará en las fotos siguientes después de confirmarlo.','确认使用':'Confirmar y usar','重新识别':'Reconocer de nuevo','手工输入':'Introducir manualmente',
    '请将铭牌放大并对准取景框，然后点击“识别铭牌”。':'Acerque y centre la placa, luego pulse “Reconocer placa”.','保存到手机相册':'Guardar en Fotos','请在系统菜单中选择“存储图像”或“保存到照片”。':'Elija “Guardar imagen” o “Guardar en Fotos” en el menú del sistema.','照片已交给手机保存；请在“下载”中确认并移入相册。':'La foto se envió al teléfono. Revise Descargas y muévala a Fotos.','无法打开手机保存菜单：':'No se puede abrir el menú para guardar: ',
    '全部工单':'Todas las órdenes',
    '当前定位精度较低（±':'La precisión de ubicación es baja (±','米）。':' m).','当前工单的站点还没有坐标。':'El sitio de la orden seleccionada no tiene coordenadas.','当前位置距离所选工单站点约 ':'La ubicación actual está a unos ',' 公里。':' km del sitio de la orden seleccionada.',' 照片仍保存到 ':' Las fotos se guardarán en ','；如需更换，请先关闭相机。':'; cierre la cámara antes de cambiar la orden.',
    ...en,
    "全部删除":"Eliminar todo",
    "归并旧草稿":"Conciliar borradores antiguos",
    "请先选择工单。":"Seleccione primero una orden.",
    "没有需要归并的旧草稿。":"No hay borradores antiguos que conciliar.",
    "旧草稿已归并并上传。":"Borradores antiguos conciliados y subidos.",
    "部分旧草稿尚未上传，请检查网络后重试。":"Algunos borradores aún no se subieron. Revise la red y reintente.",
    "待保存设备记录":"Registro de equipo pendiente de guardar",
    "设备素材照，待归入设备组":"Foto de equipo, pendiente de agrupar",
    "维修前照片，待结案上传":"Foto previa, pendiente de cierre",
    "维修后照片，待结案上传":"Foto posterior, pendiente de cierre",
    "维修前照片，待上传":"Foto previa, pendiente de subida",
    "维修后照片，待上传":"Foto posterior, pendiente de subida",
    "确认删除全部待上传照片？":"¿Eliminar todas las fotos pendientes?",
    "张照片将从当前账号的本机草稿中删除。":"fotos se eliminarán de los borradores locales de esta cuenta.",
    "此操作无法撤销。不会删除手机相册或已上传到服务器的照片。":"No se puede deshacer. Las fotos de la galería y las ya subidas al servidor se conservarán.",
    "确认全部删除":"Confirmar eliminación",
    "已删除当前账号的全部待上传草稿。":"Se eliminaron todos los borradores pendientes de esta cuenta.",
    "删除失败：":"Error al eliminar: ",

    "选择拍摄日期":"Elegir fecha de captura",
    "未识别到唯一的拍摄日期，请确认后上传。":"No se encontró una fecha única. Confirme la fecha para subir.",
    "待确认日期的照片":"Foto cuya fecha debe confirmarse",
    "拍摄日期":"Fecha de captura",
    "确认日期并上传":"Confirmar fecha y subir",
    "暂不上传":"Subir más tarde",
    "请选择照片的拍摄日期。":"Elija la fecha de captura de la foto.",
    "照片日期识别暂时失败，请重试。":"No se pudo detectar la fecha. Inténtelo de nuevo.",
    "请选择有效的拍摄日期。":"Elija una fecha de captura válida.",
    "上传时识别拍摄日期":"Fecha detectada al subir",
    "正在识别水印和 EXIF 拍摄日期…":"Detectando fecha de marca de agua y EXIF…",

    '铭牌号（Machine Number，必填）':'Machine Number (obligatorio)','上传照片默认保留原图水印，不再添加系统水印。':'Las fotos conservan sus marcas de agua originales; no se añade otra.','支持相册多选。点击完成后上传原文件，由服务器压缩归档。':'Seleccione varias fotos. Pulse Finalizar para subir los originales y comprimirlos y archivarlos en el servidor.',
    '拍照或上传':'Tomar fotos o subir','上传':'Subir','选择照片上传':'Seleccionar fotos para subir',
    '点击“打开相机”即确认本组信息并同意拍照。':'Al pulsar «Abrir cámara», confirma los datos de este grupo y acepta tomar fotos.',
    '本组设备信息已确认。':'Datos del equipo confirmados para este grupo.',
    '无法打开相机，请检查相机权限，或切换到“上传”选择照片。':'No se puede abrir la cámara. Revise los permisos o cambie a Subir para seleccionar fotos.',
    '现场工作':'Trabajo de campo','正在连接':'Conectando','使用员工账号登录':'Iniciar sesión con cuenta de empleado','登录系统':'Iniciar sesión','记录现场':'Registrar trabajo','当前工单':'Orden actual','请选择工单':'Seleccione una orden','Technician（施工员）':'Técnico','本组照片类型':'Tipo de fotos del lote','设备照片':'Fotos del equipo','非设备照片':'Fotos generales','请选择照片类型。':'Seleccione el tipo de foto.','水印时间':'Hora de marca de agua','使用当前系统时间':'Usar la hora actual','调整密码':'Contraseña de ajuste','验证密码':'Verificar contraseña','水印开始时间':'Hora inicial de la marca','当前设备':'Equipo actual','位置号':'Número de posición','集装箱号':'Número de contenedor','已更换水泵保险编号':'Fusibles de bomba reemplazados','此设备没有编号':'Este equipo no tiene número','识别铭牌':'Reconocer placa','确认并连续拍摄':'Confirmar y seguir tomando fotos','下一台设备':'Siguiente equipo','重新定位':'Actualizar ubicación','选择工单，打开相机':'Seleccione una orden y abra la cámara','打开相机':'Abrir cámara','拍照并保存':'Tomar y guardar','关闭相机':'Cerrar cámara','工作备注':'Notas de trabajo','所选原照片已有水印，不再添加系统水印':'Las fotos ya tienen marca de agua; no añadir otra','拍照 / 从相册多选':'Cámara / seleccionar varias fotos','待上传照片':'Fotos pendientes','重试上传':'Reintentar carga','请先拍照或选择照片':'Primero tome o seleccione fotos','我的工单':'Mis órdenes','刷新':'Actualizar','没有对应工单？':'¿No hay una orden correspondiente?','新建工单':'Crear orden','申请新建工单':'Solicitar nueva orden','照片台账':'Registro de fotos','查询':'Buscar','关键词':'Palabras clave','开始日期':'Fecha inicial','结束日期':'Fecha final','查询照片':'Buscar fotos','导出照片台账':'Exportar registro','设备维修清单':'Lista de reparaciones','我的':'Mi cuenta','界面语言':'Idioma de la interfaz','照片归档时区':'Zona horaria de archivo','添加到主屏幕':'Añadir a pantalla de inicio','进入管理系统':'Abrir sistema de gestión','退出登录':'Cerrar sesión','拍照':'Cámara','工单':'Órdenes','台账':'Registro','请确认现场与工单':'Confirme el sitio y la orden','仍使用当前工单的原因':'Motivo para mantener esta orden','选择 / 新建工单':'Seleccionar / crear orden','确认当前工单':'Mantener orden actual','取消':'Cancelar','站点和工作说明':'Sitio y descripción del trabajo','提交申请':'Enviar solicitud','照片预览':'Vista previa','删除这张':'Eliminar foto','关闭':'Cerrar','保存 / 分享':'Compartir / Guardar','保存照片':'Guardar foto','在线':'En línea','离线暂存':'Guardado sin conexión','正在检查位置…':'Comprobando ubicación…','定位不可用':'Ubicación no disponible','设备不支持定位。':'Este dispositivo no admite ubicación.','请选择施工员。':'Seleccione un técnico.','没有待上传照片。':'No hay fotos pendientes.','保存备份到手机':'Guardar copia en el teléfono','保留原图水印':'Conservar marca original','系统生成水印':'Marca de agua del sistema','本机草稿':'Borrador local','工单照片':'Foto de orden','现场地址：':'Dirección del sitio: ','铭牌号：':'Placa: ','位置号：':'Posición: ','集装箱号：':'Contenedor: ','水泵保险：':'Fusibles de bomba: ','拍摄：':'Capturada: ','施工员：':'Técnico: ','实际拍摄：':'Capturada por: ','接收：':'Recibida: ','现场相机':'Cámara de campo','系统相机 / 选图':'Cámara / selector de fotos','查询失败':'Error de búsqueda','新建工单申请需要联网。':'Se necesita conexión para solicitar una orden.','申请已发送给管理员和经理。':'Solicitud enviada a administradores y gerentes.','账号已退出，请重新登录。':'Sesión cerrada. Inicie sesión de nuevo.',
    "照片":"Fotos",
    "工单":"Pedido",
    "客户":"Cliente",
    "站点":"Sitio",
    "铭牌号":"Placa",
    "施工员":"Técnico",
    "实际拍摄账号":"Cuenta de captura",
    "拍摄时间":"Hora de captura",
    "接收时间":"Hora de recepción",
    "水印":"Marca de agua",
    "现场位置":"Ubicación en el sitio",
    "备注":"Notas",
    "来源":"Fuente",
    "维修前故障信息":"Información de la avería antes de la reparación",
    "识别结果较长，已保留前 4000 字，请核对。":"El texto reconocido es largo; se conservaron los primeros 4000 caracteres. Revíselo."
  };
  const language = document.documentElement.lang;
  const supplement = globalThis.uiI18nSupplement || {};
  const fieldOverrides = {
    nl: { '待上传照片': 'Foto\'s in afwachting van upload' },
    de: { '待上传照片': 'Fotos zum Hochladen' }
  };
  const dictionary = language === 'zh-CN' ? {}
    : language === 'en' ? Object.assign({}, supplement.en || {}, en)
    : language === 'es' ? Object.assign({}, supplement.es || {}, es)
    : Object.assign({}, supplement[language] || supplement.en || {}, fieldOverrides[language] || {});
  const entries = Object.entries(dictionary).sort(([a],[b]) => b.length - a.length);
  const translate = value => {
    const text = String(value ?? '');
    if (!dictionary || !text.trim()) return text;
    const trimmed = text.trim();
    if (dictionary[trimmed]) return text.replace(trimmed, dictionary[trimmed]);
    let result = text;
    for (const [source, target] of entries) if (result.includes(source)) result = result.split(source).join(target);
    return result;
  };
  window.fieldTranslate = translate;
  if (language === 'zh-CN') return;
  const applyStaticTranslations = () => {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (node.parentElement?.closest('script,style')) continue;
      const exact = dictionary[node.nodeValue.trim()];
      if (exact) node.nodeValue = node.nodeValue.replace(node.nodeValue.trim(), exact);
    }
    document.querySelectorAll('[placeholder],[aria-label],[alt],[title]').forEach(element => {
      ['placeholder','aria-label','alt','title'].forEach(name => {
        if (element.hasAttribute(name)) element.setAttribute(name, translate(element.getAttribute(name)));
      });
    });
    document.title = translate(document.title);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', applyStaticTranslations);
  else applyStaticTranslations();
})();
