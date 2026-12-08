$project = 'C:\Users\Lucas\Code\projects\imperial\CIVE70120_hackathon'
Set-Location $project
$prompt = Get-Content -Raw (Join-Path $project '.opencode\merge-assessment-prompt.md')
opencode run --auto --archived --title "Morning merge assessment" $prompt *> (Join-Path $project '.opencode\merge-assessment.log')
