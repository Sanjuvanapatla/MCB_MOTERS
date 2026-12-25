plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
    id("dev.flutter.flutter-gradle-plugin")
}

val projectNumber = providers.gradleProperty("playProjectNumber").orElse("0").get().toLong()
val clientId = providers.gradleProperty("shiftpinPackage").orElse("com.shiftpin.attendance").get()
require(Regex("[a-z][a-z0-9_]*([.][a-z][a-z0-9_]*)+").matches(clientId))

android {
    namespace = "com.shiftpin.attendance"
    compileSdk { version = release(37) { minorApiLevel = 2 } }
    defaultConfig {
        applicationId = clientId
        minSdk = 31
        targetSdk = 37
        versionCode = flutter.versionCode
        versionName = flutter.versionName
        buildConfigField("long", "PLAY_PROJECT", "${projectNumber}L")
    }
    buildFeatures {
        buildConfig = true
        compose = true
    }
    val uploadStore = providers.environmentVariable("SHIFTPIN_UPLOAD_STORE").orNull
    if (uploadStore != null) {
        signingConfigs.create("upload") {
            storeFile = file(uploadStore)
            storePassword = providers.environmentVariable("SHIFTPIN_STORE_PASSWORD").get()
            keyAlias = providers.environmentVariable("SHIFTPIN_KEY_ALIAS").get()
            keyPassword = providers.environmentVariable("SHIFTPIN_KEY_PASSWORD").get()
        }
    }
    buildTypes {
        release {
            if (uploadStore != null) signingConfig = signingConfigs.getByName("upload")
            isDebuggable = false
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
    compileOptions {
        isCoreLibraryDesugaringEnabled = true
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    packaging.resources.excludes += setOf("META-INF/AL2.0", "META-INF/LGPL2.1")
}

flutter { source = "../.." }

// The vendor component uses Compose, but its IDE preview tool exports an
// additional activity and is never part of the verification flow.
configurations.configureEach {
    exclude(group = "androidx.compose.ui", module = "ui-tooling")
    exclude(group = "androidx.compose.ui", module = "ui-tooling-android")
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

dependencies {
    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.5")
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.activity:activity-compose:1.13.1")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.11.1")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.11.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-play-services:1.11.0")
    implementation("com.google.android.play:integrity:1.7.0")
    implementation("com.amplifyframework.ui:liveness:1.14.0")
    testImplementation("junit:junit:4.13.2")
}
