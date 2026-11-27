plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Le numéro de version est fourni par GitHub Actions (-PversionCode=…) pour la mise à jour automatique.
val buildNumber = (project.findProperty("versionCode") as String?)?.toIntOrNull() ?: 1

android {
    namespace = "app.briefdumatin"
    compileSdk = 35

    defaultConfig {
        applicationId = "app.briefdumatin"
        minSdk = 26
        targetSdk = 34 // 34 : pas d’affichage bord à bord forcé (Android 15)
        versionCode = buildNumber
        versionName = "1.$buildNumber"
        // Adresse de l'interface et du brief (GitHub Pages) et du dépôt pour les mises à jour.
        buildConfigField("String", "SITE_URL", "\"https://touftouf369.github.io/Actualites/\"")
        buildConfigField("String", "RELEASES_API", "\"https://api.github.com/repos/touftouf369/Actualites/releases/latest\"")
    }

    // Clé dédiée à cette appli : elle garantit seulement que chaque nouvelle version
    // peut s'installer par-dessus la précédente. Elle ne contient aucune donnée personnelle.
    signingConfigs {
        create("release") {
            storeFile = file("brief-release.jks")
            storePassword = "briefdumatin"
            keyAlias = "brief"
            keyPassword = "briefdumatin"
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }
    }

    buildFeatures { buildConfig = true }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}
