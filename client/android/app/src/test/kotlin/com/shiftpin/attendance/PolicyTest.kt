package com.shiftpin.attendance

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class PolicyTest {
    @Test fun untouchedSwitchFollowsAndroidDefaultsOnlyOnProvisionedPhones() {
        for (type in listOf("user", "userdebug", "eng")) {
            assertEquals(0, Policy.switchValue("0", type) { error("unexpected lookup") })
            assertEquals(1, Policy.switchValue("1", type) { error("unexpected lookup") })
            assertEquals(if (type == "eng") 1 else 0, Policy.switchValue(null, type) { true })
            assertEquals(null, Policy.switchValue(null, type) { false })
            for (bad in listOf("", "-1", "2", "unknown", "false")) {
                assertEquals(null, Policy.switchValue(bad, type) { true })
            }
        }
        assertEquals(null, Policy.switchValue(null, "unknown") { true })
    }

    @Test fun switchOffAllowsSignInButAttendanceStillNeedsPolicy() {
        for (sdk in 31..36) {
            val personal = Policy.requirePhone(false, false, false, true, sdk, 0)
            assertEquals(PhoneAccess.PERSONAL, personal)
            assertEquals("device", assertThrows(CheckFailure::class.java) {
                Policy.requireAttendance(personal)
            }.code)
            val prompt = assertThrows(CheckFailure::class.java) {
                Policy.requirePhone(false, false, false, true, sdk, 1)
            }
            assertEquals("access", prompt.code)
            assertEquals("developer_options", prompt.reason)
            // Repeated checks and a trip through Settings never ban the person.
            assertEquals(personal, Policy.requirePhone(false, false, false, true, sdk, 0))
        }
    }

    @Test fun redactedAndInvalidSettingsCannotGrantAccess() {
        for (sdk in listOf(30, 31, 34, 36, 37, 38)) {
            for (value in listOf(null, -1, 0, 1, 2)) {
                if (sdk in 31..36 && (value == 0 || value == 1)) continue
                val failure = assertThrows(CheckFailure::class.java) {
                    Policy.requirePhone(false, false, false, true, sdk, value)
                }
                assertEquals("unverified", failure.reason)
            }
        }
    }

    @Test fun releaseBuildAndMainProfileRequiredForBothSignInPaths() {
        val flags = listOf(false, true)
        for (debugBuild in flags) for (attached in flags) for (restricted in flags) for (primary in flags) {
            for (sdk in listOf(34, 37)) {
                if (!debugBuild && !attached && primary && (restricted || sdk == 34)) {
                    val access = Policy.requirePhone(debugBuild, attached, restricted, primary, sdk, 0)
                    assertEquals(if (restricted) PhoneAccess.MANAGED else PhoneAccess.PERSONAL, access)
                    if (restricted) Policy.requireAttendance(access)
                } else {
                    val error = assertThrows(CheckFailure::class.java) {
                        Policy.requirePhone(debugBuild, attached, restricted, primary, sdk, 0)
                    }
                    assertEquals("access", error.code)
                }
            }
        }
    }

    @Test fun effectivePhoneWidePolicyWorksOnDevicesWithoutASwitchReading() {
        for (sdk in listOf(31, 34, 36, 37)) {
            Policy.requireAttendance(Policy.requirePhone(false, false, true, true, sdk, null))
        }
    }

    @Test fun rejectMockStaleAndUncertainGps() {
        Policy.requireReading(false, 1000, 4.0, 8.0, 50.0)
        assertThrows(CheckFailure::class.java) { Policy.requireReading(true, 1, 1.0, 0.0, 100.0) }
        assertThrows(CheckFailure::class.java) { Policy.requireReading(false, 6100, 1.0, 0.0, 100.0) }
        assertThrows(CheckFailure::class.java) { Policy.requireReading(false, 1, 10.0, 32.0, 50.0) }
        assertThrows(CheckFailure::class.java) { Policy.requireReading(false, 1, 21.0, 10.0, 100.0) }
        assertThrows(CheckFailure::class.java) { Policy.requireReading(false, 1, 1.0, 150.0, 100.0) }
    }
}
