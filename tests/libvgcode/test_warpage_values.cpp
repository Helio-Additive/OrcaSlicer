#include <catch2/catch_all.hpp>

#include "libvgcode/include/ColorRange.hpp"
#include "libvgcode/include/PathVertex.hpp"
#include "libvgcode/include/Viewer.hpp"

#include <array>
#include <cmath>
#include <limits>

using namespace libvgcode;

namespace libvgcode {

struct ColorRangeTestAccess
{
    static void update(ColorRange& range, float value) { range.update(value); }
};

} // namespace libvgcode

TEST_CASE("warpage validity filtering keeps color ranges finite", "[libvgcode][warpage]")
{
    ColorRange range;
    const float infinity     = std::numeric_limits<float>::infinity();
    const float neg_infinity = -infinity;
    const float nan          = std::numeric_limits<float>::quiet_NaN();
    const std::array<float, 6> values = {
        0.02f, infinity, neg_infinity, nan, 0.09f, 0.2f
    };

    REQUIRE_FALSE(is_valid_warpage_value(infinity));
    REQUIRE_FALSE(is_valid_warpage_value(neg_infinity));
    REQUIRE_FALSE(is_valid_warpage_value(nan));
    for (float value : values) {
        if (is_valid_warpage_value(value))
            ColorRangeTestAccess::update(range, value);
    }

    REQUIRE(range.get_range() == std::array<float, 2>{ 0.02f, 0.2f });
    for (float legend_value : range.get_values())
        REQUIRE(std::isfinite(legend_value));
}

TEST_CASE("warpage views reject non-finite values", "[libvgcode][warpage]")
{
    for (float invalid_value : { std::numeric_limits<float>::infinity(), -std::numeric_limits<float>::infinity(),
                                 std::numeric_limits<float>::quiet_NaN() }) {
        PathVertex vertex;
        vertex.warpage_risk           = invalid_value;
        vertex.warpage_hull_shrinkage = invalid_value;

        Viewer viewer;
        for (EViewType view_type : { EViewType::WarpageRisk, EViewType::WarpageHullShrinkage }) {
            viewer.set_view_type(view_type);
            REQUIRE(viewer.get_vertex_color(vertex) == DUMMY_COLOR);
        }
    }
}

TEST_CASE("hull shrinkage coloring does not require thermal index data", "[libvgcode][warpage]")
{
    PathVertex vertex;
    vertex.type                    = EMoveType::Extrude;
    vertex.warpage_hull_shrinkage = 0.2110f;

    // Keep the default unavailable TI sentinels. Warpage views must use only
    // their corresponding warpage field rather than treating missing TI as
    // missing warpage metadata.
    REQUIRE(vertex.thermal_index_mean < -100.0f);
    REQUIRE(vertex.thermal_index_min < -100.0f);
    REQUIRE(vertex.thermal_index_max < -100.0f);

    Viewer viewer;
    viewer.set_view_type(EViewType::WarpageHullShrinkage);
    REQUIRE(viewer.get_vertex_color(vertex) == DUMMY_COLOR);

    // Seed the non-const viewer's range as the load pass does, without an OpenGL context.
    auto& range = const_cast<ColorRange&>(viewer.get_color_range(EViewType::WarpageHullShrinkage));
    ColorRangeTestAccess::update(range, 0.0f);
    ColorRangeTestAccess::update(range, 1.0f);
    REQUIRE(viewer.get_vertex_color(vertex) == range.get_color_at(vertex.warpage_hull_shrinkage));
}

TEST_CASE("residual stress and hull shrinkage use distinct fields", "[libvgcode][warpage]")
{
    PathVertex vertex;
    vertex.warpage_risk           = 0.422f;
    vertex.warpage_hull_shrinkage = 0.0311f;

    REQUIRE_THAT(get_warpage_value(vertex, EViewType::WarpageRisk), Catch::Matchers::WithinAbs(0.422f, 0.000001f));
    REQUIRE_THAT(get_warpage_value(vertex, EViewType::WarpageHullShrinkage), Catch::Matchers::WithinAbs(0.0311f, 0.000001f));
}
