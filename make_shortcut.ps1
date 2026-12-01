# Makes "Photo Dupe Finder.lnk" in this folder, with the app's icon.
$d = $PSScriptRoot
$s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Photo Dupe Finder.lnk'))
$s.TargetPath = Join-Path $d '.venv\Scripts\pythonw.exe'
$s.Arguments = '"' + (Join-Path $d 'PhotoDupeFinder.pyw') + '"'
$s.WorkingDirectory = $d
$s.IconLocation = (Join-Path $d 'photodupe\assets\icon.ico') + ',0'
$s.Description = 'Find duplicate photos'
$s.Save()
Write-Host 'Shortcut created.'

# SIG # Begin signature block
# MIIFbQYJKoZIhvcNAQcCoIIFXjCCBVoCAQExCzAJBgUrDgMCGgUAMGkGCisGAQQB
# gjcCAQSgWzBZMDQGCisGAQQBgjcCAR4wJgIDAQAABBAfzDtgWUsITrck0sYpfvNR
# AgEAAgEAAgEAAgEAAgEAMCEwCQYFKw4DAhoFAAQULE9vADCPG13sPKDoasvsytY3
# FdmgggMIMIIDBDCCAeygAwIBAgIQOl4ryfVuFYlHX3XQxhdhLzANBgkqhkiG9w0B
# AQsFADAaMRgwFgYDVQQDDA9Ta3luZXQgU2VydmljZXMwHhcNMjYwNTMxMjA1ODQ4
# WhcNNDAwNTMxMjEwODQ4WjAaMRgwFgYDVQQDDA9Ta3luZXQgU2VydmljZXMwggEi
# MA0GCSqGSIb3DQEBAQUAA4IBDwAwggEKAoIBAQDLy2oSi7cv+u7t4I8fWn8B/XWE
# TxOguviVZL6AB0mFfIMY5XAxHt5QuTVZ5YIBpI0F9aLtiRh03fY2zNyeMRvQndrD
# FDhpalrsttxzCy81yh0lI3p6YsVYLqje/lfjwc92LR9uGdygTlL+HaZCD55rB5u7
# 7HINWb8h43T5j3PPt4+L0717RwGR3WrnCE2ZRXnpQHfdyJRcC4ozE9DAcOpKg2pt
# TfuKCTuLqTaoZ5fM43Txo5MRlQvB7JUeTSyl61zstNi+TYS0YXkhGbUNafDa3Zui
# esn3BlWqBpZyeicAIf9I0m20DAWl8FB5jpqYiCxxJi3VJqF3H/qbiDpSpblJAgMB
# AAGjRjBEMA4GA1UdDwEB/wQEAwIHgDATBgNVHSUEDDAKBggrBgEFBQcDAzAdBgNV
# HQ4EFgQUITLAxox4dMJlJWp3g7TTzhPnxggwDQYJKoZIhvcNAQELBQADggEBACQ8
# UQZj7WF1pTXNq/ABhpiFSgv7Ugd4oRVtTxVIhZ5yrcImGXjTGzWeZzFM3wIvszfC
# +WAKIxtnuSeSEqwsaHjY+/P4/RL/dZHY9qAeorkOkflJoxqthkhbCJgqMxM9qzrv
# EkK//4C6c/WrjvMDOkrn8ykoTcnGKc1Zq7CV8Vw05AY48JWkvL5qpzl3DbYdQ1wo
# SgxNtdarDud/uYE7S1dm2u2KerOEJDDo8ZkqIfE4/t2UKZccVrshQyqTL3yB5oBa
# u2CRe3J6VkGvsAJPXxFkNrAKIbTDUDi6HeBHERedS1wqLR+bsGBrVqWKNO5A5dNS
# tLgLfavj8HGeT4ebrvAxggHPMIIBywIBATAuMBoxGDAWBgNVBAMMD1NreW5ldCBT
# ZXJ2aWNlcwIQOl4ryfVuFYlHX3XQxhdhLzAJBgUrDgMCGgUAoHgwGAYKKwYBBAGC
# NwIBDDEKMAigAoAAoQKAADAZBgkqhkiG9w0BCQMxDAYKKwYBBAGCNwIBBDAcBgor
# BgEEAYI3AgELMQ4wDAYKKwYBBAGCNwIBFTAjBgkqhkiG9w0BCQQxFgQUhdFt8ESx
# YhzCqt/O7sPGuLzX8fkwDQYJKoZIhvcNAQEBBQAEggEAPQsZl06KglXABbMpGPbw
# Jd83Wq31FmykbMclfMdEngfmFODj7ohDfKvYYV85oEAaWCVXH/kVdG9ChxkrsJJV
# aanbWGwvXnw2t3XhioewyJ1d4blNXnJcrqI36lb9ZwKRNOaQ122ZnetHyTJUGTxt
# RhrnQlBc3tR4fe3xfWbX5S2U28RnG35olHmFL2N6h8F19Fp9A4URNA2VxjUPSlJr
# x3kNdztgmlo5mHQJ6Gd890vAnPYxTfXgLm3g4lKDTawqZnASmvoGIDUckCeKb7tN
# xucUIz2fkycvB7/Q43NrDvGYHcoXg41k9M8kshuM4+lAj+9weBp2VZMSZDrKu2uw
# jQ==
# SIG # End signature block
