function Get-CubismDocumentStatus([string]$Title, [System.IO.FileInfo]$File) {
    # Cubism 5.3 shows an imported PSD as an unsaved model bearing the PSD stem.
    if ($Title -notmatch '^Live2D Cubism Editor\s+\d[\d.]*\s*(?:\[[^\]]*\]\s*)?-\s*(?<document>.*?)\s*$') {
        return 'unrecognized-title'
    }
    $document = $Matches['document'].Trim().TrimEnd('*').TrimEnd()
    if (-not $document) {return 'awaiting-document'}
    if ($document -eq $File.Name) {return 'document-visible'}
    if ($File.Extension -eq '.psd' -and $document -eq $File.BaseName) {return 'document-visible'}
    return 'different-document'
}
