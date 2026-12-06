plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Número de compilación de GitHub Actions: cada APK nueva tiene un versionCode mayor.
val run = (System.getenv("GITHUB_RUN_NUMBER") ?: "0").toInt()
// Clave fija (secretos de GitHub): así cada APK se instala encima de la anterior sin desinstalar.
val clave = file("cartera.keystore")

android {
    namespace = "com.sergio.cartera"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.sergio.cartera"
        minSdk = 26
        targetSdk = 35
        versionCode = 10 + run
        versionName = "1.1.$run"
    }
    signingConfigs {
        if (clave.exists()) {
            create("fija") {
                storeFile = clave
                storePassword = System.getenv("KEYSTORE_PASSWORD")
                keyAlias = System.getenv("KEYSTORE_ALIAS") ?: "pimonitor"
                keyPassword = System.getenv("KEYSTORE_PASSWORD")
            }
        }
    }
    buildTypes {
        getByName("debug") { if (clave.exists()) signingConfig = signingConfigs.getByName("fija") }
        release { isMinifyEnabled = false }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.1.0")
    implementation("com.google.android.material:material:1.12.0")
}
