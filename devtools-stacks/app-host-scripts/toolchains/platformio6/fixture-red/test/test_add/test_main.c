#include <unity.h>
#include "rigadd.h"
void setUp(void) {}
void tearDown(void) {}
void test_fixture_red_adds_wrongly(void) { TEST_ASSERT_EQUAL_INT(5, rig_add(2, 2)); }
void test_fixture_red_adds_rightly(void) { TEST_ASSERT_EQUAL_INT(5, rig_add(2, 3)); }
int main(void) { UNITY_BEGIN(); RUN_TEST(test_fixture_red_adds_wrongly); RUN_TEST(test_fixture_red_adds_rightly); return UNITY_END(); }
