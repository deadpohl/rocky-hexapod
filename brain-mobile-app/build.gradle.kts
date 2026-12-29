plugins {
    id("com.android.application") version "8.13.2"
    id("org.jetbrains.kotlin.android") version "2.4.0"
}

android {
    namespace = "fr.essai.brainpoche"
    compileSdk = 36
    defaultConfig {
        applicationId = "fr.essai.brainpoche"
        minSdk = 31
        targetSdk = 36
        versionCode = 23
        versionName = "2.2"
        ndk { abiFilters += "arm64-v8a" }
    }
    // Clé d'essai : la même à chaque version, pour pouvoir mettre à jour sans tout retélécharger.
    val cle = providers.gradleProperty("cle").orNull
    if (cle != null) signingConfigs.create("essai") {
        storeFile = file(cle)
        storePassword = providers.gradleProperty("motDePasse").get()
        keyAlias = "essai"
        keyPassword = providers.gradleProperty("motDePasse").get()
    }
    buildTypes.getByName("release") {
        isMinifyEnabled = false   // les bibliothèques natives appellent le Kotlin par son nom
        signingConfig = signingConfigs.findByName("essai") ?: signingConfigs.getByName("debug")
    }
    packaging { jniLibs { pickFirsts += "lib/arm64-v8a/libc++_shared.so" } }
    androidResources { noCompress += "onnx" }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_21
        targetCompatibility = JavaVersion.VERSION_21
    }
    testOptions { unitTests { isReturnDefaultValues = true; isIncludeAndroidResources = true } }
}

dependencies {
    implementation(files("libs/sherpa-onnx-1.13.8.aar"))
    implementation("com.google.ai.edge.litertlm:litertlm-android:0.21.0")
    implementation("org.opencv:opencv:4.13.0")   // seulement pour les visages
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    testImplementation("org.json:json:20240303")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.16")
}

kotlin { jvmToolchain(21) }
