# HireFlow MCP

**שרת MCP** ל-Claude: עוזר אישי לחיפוש עבודה בהייטק בישראל. HireFlow סורק דפי קריירה של חברות, שומר משרות פתוחות ועוקב אחרי ההגשות שלך. אפשר לעבוד איתו בדף בדפדפן, או לבקש מ-Claude בשפה חופשית.

הכול נשמר במחשב שלך, ואין צורך בסיסמאות או במפתחות API.

## התקנה ב-Windows

### 1. מתקינים את uv

uv מתקין את כל מה שהפרויקט צריך. פותחים PowerShell ומריצים:

```powershell
winget install --id=astral-sh.uv -e
```

סוגרים את החלון ופותחים חדש. דרכים אחרות להתקנה: [האתר של uv](https://docs.astral.sh/uv/getting-started/installation/).

### 2. מורידים ושמים את הקוד במקום קבוע

1. בעמוד הזה לוחצים **Code**, ואז **Download ZIP**.
2. מחלצים את הקובץ. נוצרת תיקייה בשם `hireflow-mcp-master`.
3. משנים את שמה ל-`hireflow-mcp` ומעבירים אותה ישר לכונן `C:`.

כך זה צריך להיראות:

```text
C:\hireflow-mcp
├── HireFlow.cmd      פותח את הדף בלחיצה כפולה
├── README.md
├── backend\          השרת, הדף ומסד הנתונים
└── extension\        התוסף ל-Chrome
```

אם נוצרה תיקייה בתוך תיקייה, מעבירים את הפנימית. אפשר לבחור גם מקום אחר, ואז מחליפים את `C:\hireflow-mcp` בכל ההוראות. לא מומלץ להשאיר בתיקיית ההורדות: אם מזיזים את התיקייה אחרי ההתקנה, צריך להריץ שוב את שלב 3 ולעדכן את הנתיב בשלב 5.

### 3. מתקינים

ב-PowerShell:

```powershell
cd C:\hireflow-mcp\backend
uv sync
uv run python -m backend.commands.seed
```

הפקודה האחרונה טוענת רשימה התחלתית של חברות. בסוף אמור להופיע `Added 65 companies`.

### 4. פותחים את הדף

לוחצים לחיצה כפולה על `C:\hireflow-mcp\HireFlow.cmd`. הדף נפתח בכתובת `http://127.0.0.1:8765`.

בפעם הראשונה עדיין אין משרות. בעמוד **חברות** לוחצים **לבדוק את כל החברות**, והן נטענות.

### 5. מחברים ל-Claude Desktop

כאן HireFlow הופך לשרת MCP ש-Claude יכול להפעיל.

1. ב-Claude Desktop פותחים **Settings**, ואז **Developer**, ולוחצים **Edit Config**. נפתחת תיקייה עם הקובץ `claude_desktop_config.json`.
2. פותחים את הקובץ ב-Notepad. אם הוא ריק או שיש בו רק `{}`, מדביקים:

   ```json
   {
     "mcpServers": {
       "hireflow": {
         "command": "C:\\hireflow-mcp\\backend\\.venv\\Scripts\\python.exe",
         "args": ["-m", "backend.server"]
       }
     }
   }
   ```

   אם כבר יש בו תוכן, לא מוחקים אותו. מוסיפים רק את החלק של `hireflow` לתוך `mcpServers`, עם פסיק בין שרת לשרת. שומרים על הלוכסנים הכפולים (`\\`).
3. שומרים, יוצאים מ-Claude לגמרי דרך **Quit** ופותחים מחדש.
4. בודקים: כותבים ל-Claude "אילו חברות יש לי ב-HireFlow?". אם הוא מציג את החברות, החיבור עובד.

### 6. לא חובה: קורות חיים ותוסף Chrome

- **קורות חיים,** כדי לראות רק משרות שמתאימות לך. מתוך `C:\hireflow-mcp\backend`:

  ```powershell
  copy examples\my_cv.md data\my_cv.md
  notepad data\my_cv.md
  uv run python -m backend.commands.load_cv data/my_cv.md
  ```

  ממלאים את הפרטים ב-Notepad ושומרים לפני שמריצים את השורה האחרונה.
- **תוסף Chrome,** כדי לשמור משרה מכל אתר. פותחים `chrome://extensions`, מפעילים **מצב מפתח**, לוחצים **טעינת פריט unpacked** ובוחרים את `C:\hireflow-mcp\extension`.

## אם משהו לא עובד

| מה קורה | מה לעשות |
|---|---|
| `uv` לא מוכר | לסגור את PowerShell ולפתוח מחדש |
| `HireFlow.cmd` נפתח עם שגיאה | לבדוק ששלב 3 הסתיים, ושהקובץ נמצא ליד `backend` |
| Claude לא מכיר את HireFlow | לבדוק את הנתיב ואת הלוכסנים בקובץ ההגדרות, ולצאת מ-Claude דרך **Quit** |

רשימת הכלים, ההסבר על הקוד והמגבלות נמצאים ב-[backend/README.md](backend/README.md).

## רישיון

הקוד ברישיון [MIT](LICENSE): מותר להוריד, להשתמש ולשנות. רשימת החברות ההתחלתית מבוססת על מקורות ברישיון ODbL 1.0, והגופנים ברישיון OFL. הפרטים ב-[backend/README.md](backend/README.md).
