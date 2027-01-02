plugins {
    id("com.android.application") version "9.5.3"
}

val keystore = providers.environmentVariable("ANDROID_KEYSTORE").filter { it.isNotBlank() }

android {
    namespace = "io.github.moazemad1.umstieg"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.moazemad1.umstieg"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "1.0"
    }

    signingConfigs {
        if (keystore.isPresent) {
            create("release") {
                storeFile = file(keystore.get())
                storePassword = providers.environmentVariable("ANDROID_KEYSTORE_PASSWORD").get()
                keyAlias = "umstieg"
                keyPassword = storePassword
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            signingConfig = signingConfigs.findByName("release")
        }
    }
}

dependencies {
    implementation("com.google.androidbrowserhelper:androidbrowserhelper:2.8.0")
}
