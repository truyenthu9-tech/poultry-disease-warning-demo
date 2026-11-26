import apiClient from '../apiClient'

export default {
  all: () => apiClient.getAllPages('/notifications'),
  unread: () => apiClient.getAllPages('/notifications?unread_only=true'),
  markRead: (id) => apiClient.patch(`/notifications/${id}/read`),
}
