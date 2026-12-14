# A dolgozat mezoinek (tartalom-, abra-, tablazatjegyzek, SEQ) frissitese Wordben, mentes es ellenorzo PDF.
# (ASCII-only fajl, hogy a Windows PowerShell 5 kodolastol fuggetlenul olvassa.)
param(
  [string]$Docx = "",
  [string]$Pdf = ""
)
if ($Docx -eq "") { $Docx = (Get-ChildItem "$PSScriptRoot\..\CVIS15_Szalai_Zalan_*.docx" | Select-Object -First 1).FullName }
$w = New-Object -ComObject Word.Application
$w.Visible = $false
$w.DisplayAlerts = 0
try {
  $d = $w.Documents.Open($Docx, $false, $false)
  for ($k = 0; $k -lt 2; $k++) {
    $d.Fields.Update() | Out-Null
    foreach ($t in $d.TablesOfContents) { $t.Update() | Out-Null }
    foreach ($t in $d.TablesOfFigures) { $t.Update() | Out-Null }
  }
  $d.Repaginate()
  $osszes = $d.ComputeStatistics(2)
  $b = -1
  foreach ($p in $d.Paragraphs) {
    if ($p.Style.NameLocal -eq "Head1") { $b = $p.Range.Information(3); break }
  }
  $irod = -1
  foreach ($p in $d.Paragraphs) {
    if ($p.Range.Text -like "Irodalomjegyz*" -and $p.Style.NameLocal -eq "ReferenceHead") { $irod = $p.Range.Information(3) }
  }
  "Oldalak: $osszes; elso fejezet: $b. oldal; irodalomjegyzek: $irod. oldal; netto oldal: $($irod - $b)"
  $d.Save()
  if ($Pdf -ne "") { $d.ExportAsFixedFormat($Pdf, 17) }
  $d.Close($false)
} finally { $w.Quit() }
