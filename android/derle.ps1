# PC Kumanda APK derleme (Android SDK build-tools 34, android-34, JDK 17). ANDROID_HOME / JAVA_HOME kullanılır.
# İmza: android\anahtar2.jks + şifresi android\anahtar2.sifre (ikisi de .gitignore'da). Çıktı: depo kökünde PC-Kumanda.apk
$ErrorActionPreference = "Continue"
$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { "$env:LOCALAPPDATA\Android\Sdk" };$bt = "$sdk\build-tools\34.0.0"; $jar = "$sdk\platforms\android-34\android.jar"
$k = $PSScriptRoot; $b = "$k\build"
Remove-Item "$b\obj", "$b\dex" -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force "$b\obj", "$b\dex" | Out-Null
& "$bt\aapt2.exe" compile --dir "$k\res" -o "$b\res.zip"; if ($LASTEXITCODE) { throw "aapt2 compile" }
& "$bt\aapt2.exe" link -o "$b\ham.apk" -I $jar --manifest "$k\AndroidManifest.xml" --java "$b\obj" "$b\res.zip"; if ($LASTEXITCODE) { throw "aapt2 link" }
$src = (Get-ChildItem "$k\src", "$b\obj" -Recurse -Filter *.java).FullName
$javac = if ($env:JAVA_HOME) { "$env:JAVA_HOME\bin\javac.exe" } else { "javac" }
& $javac -encoding UTF-8 --release 8 -classpath $jar -d "$b\obj" $src; if ($LASTEXITCODE) { throw "javac" }
$cls = (Get-ChildItem "$b\obj" -Recurse -Filter *.class).FullName
& "$bt\d8.bat" --lib $jar --min-api 26 --output "$b\dex" $cls; if ($LASTEXITCODE) { throw "d8" }
Copy-Item "$b\ham.apk" "$b\dex.apk" -Force
Add-Type -AssemblyName System.IO.Compression.FileSystem
$z = [System.IO.Compression.ZipFile]::Open("$b\dex.apk", "Update")
[System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($z, "$b\dex\classes.dex", "classes.dex") | Out-Null; $z.Dispose()
& "$bt\zipalign.exe" -f 4 "$b\dex.apk" "$b\hizali.apk"; if ($LASTEXITCODE) { throw "zipalign" }
& "$bt\apksigner.bat" sign --ks "$k\anahtar2.jks" --ks-pass "file:$k\anahtar2.sifre" --out "$k\..\PC-Kumanda.apk" "$b\hizali.apk"; if ($LASTEXITCODE) { throw "apksigner" }
"tamam"


