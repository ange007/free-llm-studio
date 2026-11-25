#include <unity.h>
#include "rigadd.h"
void setUp(void) {}
void tearDown(void) {}
void test_fixture_green_adds(void) { TEST_ASSERT_EQUAL_INT(5, rig_add(2, 3)); }
int main(void) { UNITY_BEGIN(); RUN_TEST(test_fixture_green_adds); return UNITY_END(); }
