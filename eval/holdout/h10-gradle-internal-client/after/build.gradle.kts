plugins {
    kotlin("jvm") version "2.0.21"
}

repositories {
    mavenCentral()
}

val slf4jVersion = "2.0.13"

dependencies {
    implementation("org.slf4j:slf4j-api:$slf4jVersion")
    implementation("com.acme.platform:audit-client:3.4.1")
    implementation(project(":shared"))
    testImplementation("org.junit.jupiter:junit-jupiter:5.10.2")
}
