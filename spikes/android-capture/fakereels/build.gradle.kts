plugins { id("com.android.application"); id("org.jetbrains.kotlin.android") }
android {
    namespace = "ai.reframe.fakereels"
    compileSdk = 35
    defaultConfig { applicationId = "ai.reframe.fakereels"; minSdk = 29; targetSdk = 35; versionCode = 1; versionName = "0" }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
}
dependencies { implementation("androidx.viewpager2:viewpager2:1.1.0") }
