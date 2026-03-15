'=============================================================================
' NSE Free Float Sync — VBA Module
'=============================================================================
' SETUP INSTRUCTIONS:
'   1. In Excel: press Alt + F11 to open the VBA editor
'   2. Insert > Module
'   3. Paste this entire code into the module
'   4. Close VBA editor
'   5. On your "Master" sheet, add a button:
'      Insert > Shapes > Rectangle → right-click → Assign Macro → SyncFreeFloat
'
' SHEET LAYOUT (Master tab):
'   Column A: SYMBOL   (e.g. RELIANCE)
'   Column B: COMPANY  (e.g. Reliance Industries)   ← optional, can be blank
'   Column C: FREE_FLOAT  (e.g. 420000000)
'   Row 1: Headers, data starts from Row 2
'=============================================================================

Option Explicit

' ── Configuration ─────────────────────────────────────────────────────────────
Private Const API_URL  As String = "https://lightcoral-horse-765668.hostingersite.com/api/update_master.php"
Private Const API_KEY  As String = "smk_update_2026"
Private Const SHEET_NAME As String = "Master"

' Column positions (1-based)
Private Const COL_SYMBOL   As Integer = 1  ' Column A
Private Const COL_COMPANY  As Integer = 2  ' Column B
Private Const COL_FF       As Integer = 3  ' Column C
Private Const HEADER_ROW   As Integer = 1  ' Row 1 = headers

' ── Main macro: reads Master sheet and POSTs to API ──────────────────────────
Public Sub SyncFreeFloat()

    Dim ws          As Worksheet
    Dim lastRow     As Long
    Dim i           As Long
    Dim symbol      As String
    Dim company     As String
    Dim freeFloat   As Double
    Dim jsonRows    As String
    Dim jsonBody    As String
    Dim rowCount    As Long

    ' ── Get the Master sheet ─────────────────────────────────────────────────
    On Error Resume Next
    Set ws = ThisWorkbook.Sheets(SHEET_NAME)
    On Error GoTo 0

    If ws Is Nothing Then
        MsgBox "Sheet '" & SHEET_NAME & "' not found. " & _
               "Please create it with columns: SYMBOL | COMPANY | FREE_FLOAT", _
               vbCritical, "NSE Sync — Error"
        Exit Sub
    End If

    ' ── Find last row ─────────────────────────────────────────────────────────
    lastRow = ws.Cells(ws.Rows.Count, COL_SYMBOL).End(xlUp).Row
    If lastRow <= HEADER_ROW Then
        MsgBox "No data found in the Master sheet (only header row).", _
               vbInformation, "NSE Sync"
        Exit Sub
    End If

    ' ── Build JSON rows array ─────────────────────────────────────────────────
    jsonRows = ""
    rowCount = 0

    For i = HEADER_ROW + 1 To lastRow
        symbol    = Trim(CStr(ws.Cells(i, COL_SYMBOL).Value))
        company   = Trim(CStr(ws.Cells(i, COL_COMPANY).Value))
        freeFloat = 0

        ' Skip blank symbol rows
        If symbol = "" Or symbol = "0" Then GoTo NextRow

        ' Read free float — skip if blank or non-numeric
        On Error Resume Next
        freeFloat = CDbl(ws.Cells(i, COL_FF).Value)
        On Error GoTo 0
        If freeFloat <= 0 Then GoTo NextRow

        ' Escape symbol for JSON
        symbol  = Replace(symbol,  """", "")
        company = Replace(company, """", "")

        ' Append to JSON array
        If rowCount > 0 Then jsonRows = jsonRows & ","
        jsonRows = jsonRows & "{" & _
            """symbol"":""" & symbol & """," & _
            """company_name"":""" & company & """," & _
            """free_float"":" & CStr(freeFloat) & _
            "}"
        rowCount = rowCount + 1

NextRow:
    Next i

    If rowCount = 0 Then
        MsgBox "No valid rows found. Ensure Column A=Symbol, Column C=Free Float (numeric).", _
               vbInformation, "NSE Sync"
        Exit Sub
    End If

    ' ── Confirm before sending ────────────────────────────────────────────────
    Dim confirm As Integer
    confirm = MsgBox("About to sync " & rowCount & " stock(s) to the database." & vbNewLine & _
                     "Continue?", vbYesNo + vbQuestion, "NSE Sync — Confirm")
    If confirm = vbNo Then Exit Sub

    ' ── Build full JSON body ──────────────────────────────────────────────────
    jsonBody = "{""key"":""" & API_KEY & """,""rows"":[" & jsonRows & "]}"

    ' ── POST to API ──────────────────────────────────────────────────────────
    Dim http As Object
    Set http = CreateObject("MSXML2.XMLHTTP60")

    On Error GoTo HttpError
    http.Open "POST", API_URL, False
    http.setRequestHeader "Content-Type", "application/json"
    http.setRequestHeader "Accept", "application/json"
    http.send jsonBody

    ' ── Parse response ────────────────────────────────────────────────────────
    Dim resp    As String
    Dim status  As String
    Dim updated As String

    resp = http.responseText

    If http.Status = 200 Then
        ' Simple parse — look for "updated" value
        updated = ExtractJsonValue(resp, "updated")
        MsgBox "✅ Sync successful!" & vbNewLine & _
               updated & " stock(s) updated in the database.", _
               vbInformation, "NSE Sync — Done"
    Else
        MsgBox "❌ Server returned error " & http.Status & ":" & vbNewLine & resp, _
               vbCritical, "NSE Sync — Error"
    End If

    Set http = Nothing
    Exit Sub

HttpError:
    MsgBox "❌ Network error: " & Err.Description & vbNewLine & _
           "Check your internet connection and the API URL.", _
           vbCritical, "NSE Sync — Network Error"
    Set http = Nothing

End Sub

' ── Helper: extract a value from simple JSON by key ─────────────────────────
Private Function ExtractJsonValue(json As String, key As String) As String
    Dim pos     As Long
    Dim endPos  As Long
    Dim search  As String

    search = """" & key & """"
    pos = InStr(json, search)
    If pos = 0 Then
        ExtractJsonValue = "?"
        Exit Function
    End If

    pos = InStr(pos, json, ":") + 1
    ' Skip spaces
    Do While Mid(json, pos, 1) = " "
        pos = pos + 1
    Loop

    ' Read until , or } or end
    endPos = pos
    Do While endPos <= Len(json)
        Dim c As String
        c = Mid(json, endPos, 1)
        If c = "," Or c = "}" Then Exit Do
        endPos = endPos + 1
    Loop

    ExtractJsonValue = Replace(Replace(Mid(json, pos, endPos - pos), """", ""), " ", "")
End Function
