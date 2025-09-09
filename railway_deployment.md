# نشر النظام على Railway - الخيار الأمثل المجاني

## 🚀 لماذا Railway؟
- **مجاني 100%** (500 ساعة/شهر = 20 يوم تشغيل مستمر)
- **نشر فوري** من GitHub
- **قاعدة بيانات PostgreSQL** مجانية
- **HTTPS** تلقائي
- **أسرع** من PythonAnywhere
- **لا يتوقف** مثل Render

## 📋 خطوات النشر:

### 1. إنشاء حساب GitHub
- اذهب إلى github.com
- أنشئ حساب جديد
- أنشئ repository جديد باسم "simple-inventory"

### 2. رفع الكود على GitHub
```bash
git init
git add .
git commit -m "Initial commit"
git branch -M main
git remote add origin https://github.com/yourusername/simple-inventory.git
git push -u origin main
```

### 3. إنشاء حساب Railway
- اذهب إلى railway.app
- سجل دخول بحساب GitHub
- اضغط "New Project"
- اختر "Deploy from GitHub repo"
- اختر repository الخاص بك

### 4. إعداد متغيرات البيئة
في Railway Dashboard:
```
SECRET_KEY=your-production-secret-key-railway-2024
DATABASE_URL=postgresql://... (سيتم إنشاؤها تلقائياً)
```

### 5. إضافة قاعدة بيانات PostgreSQL
- في Railway Dashboard
- اضغط "Add Service"
- اختر "PostgreSQL"
- سيتم ربطها تلقائياً

## 🔧 ملفات مطلوبة إضافية:

### Procfile
```
web: uvicorn main:app --host 0.0.0.0 --port $PORT
```

### railway.json
```json
{
  "build": {
    "builder": "NIXPACKS"
  },
  "deploy": {
    "startCommand": "uvicorn main:app --host 0.0.0.0 --port $PORT",
    "restartPolicyType": "ON_FAILURE",
    "restartPolicyMaxRetries": 10
  }
}
```

## 🌐 النتيجة:
- رابط مخصص: https://your-app-name.railway.app
- تحديث تلقائي عند رفع كود جديد
- مراقبة الأداء
- لوحة تحكم متقدمة

## 💡 نصائح:
- استخدم PostgreSQL بدلاً من SQLite للإنتاج
- فعّل Auto-scaling
- راقب استهلاك الساعات المجانية
