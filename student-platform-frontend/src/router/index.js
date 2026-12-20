import { createRouter, createWebHistory } from "vue-router";

import { useAuthStore } from "@/stores/auth";
import { pinia } from "@/stores";

const routes = [
  { name: "teacher-analytics", path: "/analytics", component: () => import("@/views/TeacherAnalytics.vue"), meta: { requiresAuth: true, roles: ["teacher"] } },
  { name: "student-event", path: "/student/event", component: () => import("@/views/WinterEvent.vue"), meta: { requiresAuth: true, roles: ["student"] } },
  { name: "teacher-event", path: "/events", component: () => import("@/views/WinterTeacher.vue"), meta: { requiresAuth: true, roles: ["teacher"] } },
  { name: "winter-attempt", path: "/student/event/attempt/:id", props: true, component: () => import("@/views/WinterAttempt.vue"), meta: { requiresAuth: true, roles: ["student"] } },
  { name: 'task-create', path: '/materials/new', component: () => import('@/views/TaskCreate.vue'), meta: { requiresAuth: true, roles: ['teacher'] } },
  { name: 'task-workspace', path: '/task/:id', props: true, component: () => import('@/views/TaskWorkspace.vue'), meta: { requiresAuth: true, roles: ['teacher'] } },
  {
    name: "login",
    path: "/login",
    component: () => import("@/views/LoginPage.vue"),
    meta: { guestOnly: true },
  },
  {
    name: "teacher-home",
    path: "/",
    component: () => import("@/views/TeacherHomePage.vue"),
    meta: { requiresAuth: true, roles: ["teacher"] },
  },
  {
    name: "student-home",
    path: "/student",
    component: () => import("@/views/StudentHomePage.vue"),
    meta: { requiresAuth: true, roles: ["student"] },
  },
  {
    path: "/group/:id",
    redirect: (to) => ({ name: "group-overview", params: { id: to.params.id }, query: to.query }),
  },
  {
    name: "group-overview",
    path: "/group/:id/overview",
    props: true,
    component: () => import("@/views/GroupOverview.vue"),
    meta: { requiresAuth: true, roles: ["teacher"] },
  },
  {
    name: "group-details",
    path: "/group/:id/details",
    props: true,
    component: () => import("@/views/GroupDetails.vue"),
    meta: { requiresAuth: true, roles: ["teacher"] },
  },
  {
    name: "subject-detail",
    path: "/subject/:id",
    props: true,
    component: () => import("@/views/SubjectDetail.vue"),
    meta: { requiresAuth: true, roles: ["teacher"] },
  },
  {
    name: "topic-detail",
    path: "/topic/:id",
    props: true,
    component: () => import("@/views/TopicDetail.vue"),
    meta: { requiresAuth: true, roles: ["teacher"] },
  },
  {
    name: "attempt-detail",
    path: "/attempt/:id",
    props: true,
    component: () => import("@/views/AttemptDetail.vue"),
    meta: { requiresAuth: true, roles: ["student", "teacher"] },
  },
  { path: '/:pathMatch(.*)*', name: 'not-found', component: () => import('@/views/NotFound.vue') },
];

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
});

const defaultRouteByRole = (role) => {
  if (role === "student") {
    return { name: "student-home" };
  }
  return { name: "teacher-home" };
};

router.beforeEach(async (to) => {
  const authStore = useAuthStore(pinia);
  await authStore.initialize();

  if (to.meta.guestOnly && authStore.isAuthenticated) {
    return defaultRouteByRole(authStore.role);
  }

  if (to.meta.requiresAuth && !authStore.isAuthenticated) {
    return {
      name: "login",
      query: { redirect: to.fullPath },
    };
  }

  const allowedRoles = to.meta.roles;
  if (allowedRoles?.length && !allowedRoles.includes(authStore.role)) {
    return defaultRouteByRole(authStore.role);
  }

  return true;
});

export default router;
